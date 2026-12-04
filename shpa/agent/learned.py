"""M2 - learned fault classifier (gradient-boosted trees) used as a second opinion next to the rules.

Features are computed from the same run telemetry and detector signals the rule classifier sees. The model is
trained on labelled fault-injection data (`python -m shpa.train_classifier`) and saved to shpa/models/.
At run time it only advises: if it disagrees with the rules, the incident is sent to a human before deployment.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from ..pipeline import contract

MODEL_PATH = Path(__file__).resolve().parent.parent / "models" / "fault_classifier.joblib"
EXC_TYPES = ["KeyError", "ValueError", "TypeError"]
EXPECTATIONS = [e.name for e in contract.STAGING_EXPECTATIONS]
METRICS = ["dup_frac", "late_frac", "raw_null_passenger", "retention", "null_passenger_count", "null_payment_method"]
FEATURE_NAMES = (
    [f"exc_{t}" for t in EXC_TYPES] + ["exc_other", "schema_missing", "schema_added", "numeric_to_text",
                                       "payment_type_retyped"]
    + [f"fail_{n}" for n in EXPECTATIONS] + METRICS
    + ["z_fare_median", "z_raw_rows", "ks_D", "anomaly_score"]
)


def features(run: dict, det: dict) -> np.ndarray:
    err = run.get("error") or {}
    et = err.get("type")
    diff = run["schema_diff"]
    failed = {f["name"] for f in contract.failures(run.get("expectations") or [])}
    m = run["metrics"]
    z = det.get("zscores") or {}
    ks = det.get("ks") or {}
    row = [float(et == t) for t in EXC_TYPES] + [float(bool(et) and et not in EXC_TYPES)]
    row += [len(diff["missing"]), len(diff["added"]),
            sum(1 for t in diff["type_changed"] if t["expected"] in ("int", "float") and t["observed"] == "string"),
            float(any(t["column"] == "payment_type" for t in diff["type_changed"]))]
    row += [float(n in failed) for n in EXPECTATIONS]
    row += [float(m.get(k) or 0.0) for k in METRICS]
    row += [float(np.clip(z.get("fare_median", 0.0), -50, 50)), float(np.clip(z.get("raw_rows", 0.0), -50, 50)),
            float(ks.get("D") or 0.0), float(det.get("anomaly_score") or 0.0)]
    return np.asarray(row, dtype=float)


def ensemble(rule_cls: dict, pred: dict | None, run: dict) -> dict:
    """Combine the rule classifier with the learned model.

    Rules decide first. The model fills in only when the rules give up AND it is confident on familiar input
    (not flagged by the novelty detector). A confident disagreement is recorded and sends the incident to a human.
    """
    from .detector import CLASS_TITLES, class_evidence

    out = dict(rule_cls)
    out["source"] = "rules"
    if pred is None:
        return out
    out["model"] = pred
    known = pred["fault_class"] not in ("unclassified", "none")
    if rule_cls["fault_class"] == "unclassified" and known:
        out.update(fault_class=pred["fault_class"], confidence=pred["probability"], source="model",
                   title=CLASS_TITLES[pred["fault_class"]], evidence=class_evidence(pred["fault_class"], run))
    elif known and rule_cls["fault_class"] not in ("unclassified", pred["fault_class"]):
        out["disagreement"] = True
    return out


class LearnedClassifier:
    def __init__(self, path: Path = MODEL_PATH):
        self.model = None
        self.novelty = None
        self.meta: dict = {}
        if path.exists():
            try:
                import joblib
                bundle = joblib.load(path)
                self.model, self.meta = bundle["model"], bundle.get("meta", {})
                self.novelty = bundle.get("novelty")
            except Exception:
                self.model = None

    @property
    def available(self) -> bool:
        return self.model is not None

    def predict(self, run: dict, det: dict) -> dict | None:
        if self.model is None:
            return None
        x = features(run, det)[None, :]
        proba = self.model.predict_proba(x)[0]
        i = int(np.argmax(proba))
        cls = str(self.model.classes_[i])
        unknown_below = float(self.meta.get("unknown_below", 0.6))
        novel = bool(self.novelty is not None and self.novelty.predict(x)[0] == -1)
        return {"fault_class": cls if (proba[i] >= unknown_below and not novel) else "unclassified",
                "novel": novel,
                "raw_class": cls, "probability": round(float(proba[i]), 3),
                "top": [{"fault_class": str(c), "p": round(float(p), 3)}
                        for c, p in sorted(zip(self.model.classes_, proba), key=lambda t: -t[1])[:3]]}


