"""M1/M2 - telemetry baselines, anomaly detection and fault classification.

Three independent detectors run on every batch:
  1. rule signals      - job exceptions, upstream schema drift, failed expectations
  2. statistical       - per-metric robust z-scores against a rolling healthy baseline,
                         two-sample KS test on the raw fare distribution
  3. multivariate      - IsolationForest over the run-level telemetry vector
The classifier maps the combined signals onto the fault catalogue. Anything that
does not match a known class is UNCLASSIFIED and must be escalated to a human.
"""
from __future__ import annotations

import difflib
from collections import deque

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.ensemble import IsolationForest

from ..pipeline import contract

FEATURES = ["raw_rows", "dup_frac", "late_frac", "raw_null_passenger", "retention",
            "null_passenger_count", "null_payment_method", "fare_median", "stg_ms"]
# floors stop a perfectly constant baseline from turning tiny noise into huge z-scores
Z_FLOOR = {"raw_rows": 40.0, "dup_frac": 0.01, "late_frac": 0.01, "raw_null_passenger": 0.01,
           "retention": 0.01, "null_passenger_count": 0.01, "null_payment_method": 0.01,
           "fare_median": 0.6, "stg_ms": 15.0}
Z_ALERT = 4.0
# stg_ms and raw_rows vary with load; they inform the IsolationForest but don't alert on their own
Z_ALERT_EXEMPT = {"stg_ms", "raw_rows"}

CLASS_TITLES = {
    "schema_rename": "Upstream column rename",
    "type_change": "Upstream type change",
    "null_spike": "Null spike in required column",
    "duplicate_keys": "Duplicate primary keys",
    "late_arriving": "Late-arriving data dropped",
    "contract_change": "Upstream contract change (enum encoding)",
    "unclassified": "Unclassified anomaly",
}


def match_renames(missing: list[str], added: list[dict]) -> list[dict]:
    """Pair contract columns that disappeared with new columns that look like them."""
    pairs = []
    for m in missing:
        best, best_score = None, 0.0
        for a in added:
            name = a["column"]
            score = difflib.SequenceMatcher(None, m, name).ratio()
            expected = contract.UPSTREAM_CONTRACT.get(m)
            if expected and contract._compatible(expected, a["observed"]):
                score += 0.25
            if score > best_score:
                best, best_score = name, score
        if best and best_score >= 0.6:
            pairs.append({"expected": m, "observed": best, "score": round(best_score, 3)})
    return pairs


def _out_fare(run: dict) -> np.ndarray:
    """fare_usd as produced by the staging model (all partitions that executed)."""
    vals = [pd.to_numeric(p.out["fare_usd"], errors="coerce").dropna().to_numpy()
            for p in run.get("_parts", []) if p.out is not None and "fare_usd" in p.out.columns]
    return np.concatenate(vals) if vals else np.array([])


class Detector:
    def __init__(self, min_history: int = 12, mode: str = "full"):
        """mode: 'full' (ours), 'rules' (B1: job-failure alerting), 'stats' (B2: anomaly only)."""
        self.mode = mode
        self.min_history = min_history
        self.history: deque[dict] = deque(maxlen=240)
        self.ref_fare: np.ndarray = np.array([])
        self.iforest: IsolationForest | None = None
        self._since_fit = 0

    # ---- baseline maintenance ---------------------------------------------------
    def learn(self, run: dict) -> None:
        m = run["metrics"]
        self.history.append({k: m.get(k) for k in FEATURES})
        vals = _out_fare(run)
        if len(vals):
            self.ref_fare = np.concatenate([self.ref_fare, vals])[-4000:]
        self._since_fit += 1
        if len(self.history) >= 20 and (self.iforest is None or self._since_fit >= 25):
            X = self._matrix(list(self.history))
            self.iforest = IsolationForest(n_estimators=120, contamination="auto", random_state=0).fit(X)
            self._since_fit = 0

    def _baseline(self) -> dict[str, tuple[float, float]]:
        out = {}
        for f in FEATURES:
            vals = np.array([h[f] for h in self.history if h.get(f) is not None], dtype=float)
            if len(vals) >= self.min_history:
                med = float(np.median(vals))
                mad = float(np.median(np.abs(vals - med))) * 1.4826
                out[f] = (med, max(mad, Z_FLOOR[f]))
        return out

    def _matrix(self, rows: list[dict]) -> np.ndarray:
        base = self._baseline()
        X = []
        for r in rows:
            X.append([r.get(f) if r.get(f) is not None else base.get(f, (0.0, 1.0))[0] for f in FEATURES])
        return np.asarray(X, dtype=float)

    # ---- detection ----------------------------------------------------------------
    def observe(self, run: dict) -> dict:
        m = run["metrics"]
        signals: list[dict] = []

        if run.get("error"):
            signals.append({"kind": "job_failure", "stage": "stg_trips", "type": run["error"]["type"],
                            "message": run["error"]["message"]})

        if self.mode == "full":
            diff = run["schema_diff"]
            if diff["drifted"]:
                signals.append({"kind": "schema_drift", "missing": diff["missing"],
                                "added": [a["column"] for a in diff["added"]],
                                "type_changed": [t["column"] for t in diff["type_changed"]]})
            for f in contract.failures(run.get("expectations") or []):
                signals.append({"kind": "expectation", "name": f["name"], "column": f["column"],
                                "observed": f["observed"], "detail": f["detail"]})

        zscores, ks, score = {}, None, None
        if self.mode in ("full", "stats"):
            base = self._baseline()
            for f, (med, scale) in base.items():
                v = m.get(f)
                if v is None:
                    continue
                z = (float(v) - med) / scale
                zscores[f] = round(z, 2)
                if abs(z) >= Z_ALERT and f not in Z_ALERT_EXEMPT:
                    signals.append({"kind": "metric_outlier", "metric": f, "value": v,
                                    "baseline": round(med, 4), "z": round(z, 1)})
            cur = _out_fare(run)
            if len(self.ref_fare) > 500 and len(cur) > 30:
                res = stats.ks_2samp(cur, self.ref_fare)
                ks = {"column": "fare_usd", "D": round(float(res.statistic), 3), "p": float(res.pvalue)}
                if res.statistic > 0.3 and res.pvalue < 1e-6:
                    signals.append({"kind": "distribution_drift", "column": "fare_usd",
                                    "D": ks["D"], "p": ks["p"]})
            if self.iforest is not None:
                X = self._matrix([{k: m.get(k) for k in FEATURES}])
                score = round(float(-self.iforest.decision_function(X)[0]), 4)
                if score > 0.12 and self.mode == "stats" and not signals:
                    signals.append({"kind": "multivariate_outlier", "score": score})

        if self.mode == "full":
            # open an incident only on hard evidence; a lone statistical blip is logged, not escalated
            strong = {"job_failure", "expectation", "distribution_drift"}
            outliers = [s for s in signals if s["kind"] == "metric_outlier"]
            anomalous = run["status"] != "healthy" or any(s["kind"] in strong for s in signals) or len(outliers) >= 2
        else:
            anomalous = bool(signals)
        classification = classify(signals, run) if (anomalous and self.mode == "full") else (
            {"fault_class": "anomaly", "confidence": 0.0, "title": "Anomaly", "evidence": {}} if anomalous else None)
        return {"anomalous": anomalous, "signals": signals, "zscores": zscores, "ks": ks,
                "anomaly_score": score, "classification": classification}


def class_evidence(cls: str, run: dict) -> dict:
    """Evidence dict for a given class, computed directly from the run (no thresholds)."""
    diff, m = run["schema_diff"], run["metrics"]
    if cls == "schema_rename":
        return {"renames": match_renames(diff["missing"], diff["added"])}
    if cls == "type_change":
        return {"columns": [t for t in diff["type_changed"] if t["expected"] in ("int", "float") and t["observed"] == "string"]}
    if cls == "null_spike":
        return {"column": "passenger_count", "null_frac": m.get("raw_null_passenger")}
    if cls == "duplicate_keys":
        return {"column": "trip_id", "dup_frac": m.get("dup_frac")}
    if cls == "late_arriving":
        return {"late_frac": m.get("late_frac"), "retention": m.get("retention")}
    if cls == "contract_change":
        pay = [t for t in diff["type_changed"] if t["column"] == "payment_type"]
        batch = run.get("_batch")
        values = ([str(v) for v in batch.raw["payment_type"].dropna().unique()[:20]]
                  if batch is not None and "payment_type" in batch.raw.columns else [])
        return {"column": "payment_type", "observed": pay[0] if pay else {}, "values": values}
    return {}


def classify(signals: list[dict], run: dict) -> dict:
    diff = run["schema_diff"]
    m = run["metrics"]
    err = run.get("error") or {}
    failed = {s["name"] for s in signals if s["kind"] == "expectation"}
    has = lambda frag: any(frag in n for n in failed)  # noqa: E731
    cands: list[tuple[str, float, dict]] = []

    if err.get("type") == "KeyError" and diff["missing"]:
        pairs = match_renames(diff["missing"], diff["added"])
        if pairs:
            cands.append(("schema_rename", 0.95, {"renames": pairs}))
    numeric_to_text = [t for t in diff["type_changed"] if t["expected"] in ("int", "float") and t["observed"] == "string"]
    if err.get("type") in ("ValueError", "TypeError") and numeric_to_text:
        cands.append(("type_change", 0.92, {"columns": numeric_to_text}))
    if has("not_be_null[passenger_count]") and (m.get("raw_null_passenger") or 0) > 0.02:
        cands.append(("null_spike", 0.90, {"column": "passenger_count", "null_frac": m.get("raw_null_passenger")}))
    if has("unique[trip_id]") and (m.get("dup_frac") or 0) > 0:
        cands.append(("duplicate_keys", 0.93, {"column": "trip_id", "dup_frac": m.get("dup_frac")}))
    if has("row_retention") and (m.get("late_frac") or 0) > 0.05:
        cands.append(("late_arriving", 0.90, {"late_frac": m.get("late_frac"), "retention": m.get("retention")}))
    pay = [t for t in diff["type_changed"] if t["column"] == "payment_type"]
    if pay and (has("payment_method") or err):
        values = []
        batch = run.get("_batch")
        if batch is not None and "payment_type" in batch.raw.columns:
            values = [str(v) for v in batch.raw["payment_type"].dropna().unique()[:20]]
        cands.append(("contract_change", 0.92, {"column": "payment_type", "observed": pay[0], "values": values}))

    if not cands:
        return {"fault_class": "unclassified", "confidence": 0.0, "title": CLASS_TITLES["unclassified"],
                "evidence": {}, "alternatives": []}
    cands.sort(key=lambda c: -c[1])
    top = cands[0]
    return {"fault_class": top[0], "confidence": top[1], "title": CLASS_TITLES[top[0]], "evidence": top[2],
            "alternatives": [{"fault_class": c[0], "confidence": c[1]} for c in cands[1:]]}


