"""M5 - shadow validation: the safety gate every deployment must pass.

A data pipeline has no test suite to act as a repair oracle (the gap called out
for APR in Review 2), so the validator builds one from history:

  gate  static policy         - AST policy check (imports, I/O, dunders)
  gate  executes              - candidate runs on the incident batch in the sandbox
  0.35  incident contract     - output passes the full staging expectation suite
  0.30  differential history  - on K recent healthy batches, output == stable version's output
  0.15  historical contract   - those outputs also pass the suite
  0.10  schema stability      - contract columns and dtypes unchanged vs stable
  0.10  performance           - runtime within 3x of stable (+30 ms)

confidence = sum of weights of passed checks (0 if any gate fails).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..pipeline import contract
from . import sandbox

WEIGHTS = {"incident_contract": 0.35, "differential": 0.30, "history_contract": 0.15,
           "schema_stability": 0.10, "performance": 0.10}


def _frames_equal(a: pd.DataFrame, b: pd.DataFrame) -> tuple[bool, str]:
    cols = [c for c in contract.STAGING_COLUMNS if c in a.columns and c in b.columns]
    if len(a) != len(b):
        return False, f"row count {len(a)} vs {len(b)}"
    if not cols:
        return False, "no comparable columns"
    a2 = a[cols].sort_values("trip_id").reset_index(drop=True) if "trip_id" in cols else a[cols]
    b2 = b[cols].sort_values("trip_id").reset_index(drop=True) if "trip_id" in cols else b[cols]
    for c in cols:
        x, y = a2[c], b2[c]
        if pd.api.types.is_numeric_dtype(x) and pd.api.types.is_numeric_dtype(y):
            xv = pd.to_numeric(x, errors="coerce").astype(float).to_numpy()
            yv = pd.to_numeric(y, errors="coerce").astype(float).to_numpy()
            if not np.allclose(xv, yv, rtol=1e-6, atol=1e-6, equal_nan=True):
                return False, f"values differ in {c}"
        elif not (x.astype(str).to_numpy() == y.astype(str).to_numpy()).all():
            return False, f"values differ in {c}"
    return True, "identical"


class ShadowValidator:
    def __init__(self, threshold: float = 0.85):
        self.threshold = threshold

    def validate(self, candidate: str, stable: str, incident: dict, history: list[dict]) -> dict:
        checks: list[dict] = []

        def add(cid, label, ok, detail, gate=False):
            checks.append({"id": cid, "label": label, "passed": bool(ok), "detail": detail,
                           "gate": gate, "weight": 0.0 if gate else WEIGHTS[cid]})

        policy = sandbox.static_check(candidate)
        add("static_policy", "Static policy check", policy["ok"],
            "no forbidden imports, I/O or dunder access" if policy["ok"] else "; ".join(policy["issues"]), gate=True)
        if not policy["ok"]:
            return self._finish(checks, None, {})

        inputs = [incident] + history
        sbx = sandbox.run({"candidate": candidate, "stable": stable}, inputs)
        if not sbx["ok"]:
            add("executes", "Executes in sandbox", False, sbx["error"], gate=True)
            return self._finish(checks, sbx, {})
        cand, stab = sbx["results"]["candidate"], sbx["results"]["stable"]

        first = cand[0]
        add("executes", "Executes on incident batch", first["ok"],
            f"{len(first['out'])} rows in {first['ms']:.0f} ms (isolated process)" if first["ok"]
            else f"{first['error']['type']}: {first['error']['message']}", gate=True)
        if not first["ok"]:
            return self._finish(checks, sbx, {"error": first["error"]})

        inc_res = contract.evaluate(first["out"], incident["raw"])
        fails = contract.failures(inc_res)
        add("incident_contract", "Incident batch passes staging suite", not fails,
            f"{len(inc_res) - len(fails)}/{len(inc_res)} expectations pass" +
            (f"; failing: {', '.join(f['name'] for f in fails)}" if fails else ""))

        # known-good history = batches the current stable version handles cleanly (max 5)
        pairs = [(c, s_, history[i]) for i, (c, s_) in enumerate(zip(cand[1:], stab[1:]))
                 if s_["ok"] and contract.passed(contract.evaluate(s_["out"], history[i]["raw"]))][:5]
        hist_c = [p[0] for p in pairs]
        hist_s = [p[1] for p in pairs]
        history = [p[2] for p in pairs]
        same = 0
        diffs = []
        hist_contract_ok = 0
        schema_ok = True
        for i, (c, s) in enumerate(zip(hist_c, hist_s)):
            if not c["ok"]:
                diffs.append(f"batch {i + 1}: {c['error']['type']}")
                continue
            if s["ok"]:
                eq, why = _frames_equal(c["out"], s["out"])
                same += eq
                if not eq:
                    diffs.append(f"batch {i + 1}: {why}")
                for col in contract.STAGING_COLUMNS:
                    if col in s["out"].columns and (col not in c["out"].columns or
                                                    c["out"][col].dtype != s["out"][col].dtype):
                        schema_ok = False
            if contract.passed(contract.evaluate(c["out"], history[i]["raw"])):
                hist_contract_ok += 1
        k = len(hist_c)
        add("differential", f"Differential test vs stable on {k} historical batches",
            k > 0 and same == k, f"{same}/{k} outputs identical" + (f"; {diffs[0]}" if diffs else ""))
        add("history_contract", "Historical outputs pass staging suite", k > 0 and hist_contract_ok == k,
            f"{hist_contract_ok}/{k} batches pass")
        add("schema_stability", "Contract columns & dtypes unchanged", schema_ok,
            "matches stable version" if schema_ok else "dtype or column drift vs stable")

        c_ms = float(np.mean([r["ms"] for r in cand if r["ok"]])) if any(r["ok"] for r in cand) else 0.0
        s_ms = float(np.mean([r["ms"] for r in hist_s])) if hist_s else c_ms
        perf_ok = c_ms <= 3 * s_ms + 30
        add("performance", "Runtime overhead within budget", perf_ok,
            f"{c_ms:.1f} ms vs stable {s_ms:.1f} ms")

        return self._finish(checks, sbx, {"incident_expectations": inc_res,
                                          "rows_out": len(first["out"]),
                                          "preview": first["out"].head(5).astype(str).to_dict("records")})

    def _finish(self, checks: list[dict], sbx: dict | None, extra: dict) -> dict:
        gates_ok = all(c["passed"] for c in checks if c["gate"])
        conf = round(sum(c["weight"] for c in checks if c["passed"] and not c["gate"]), 3) if gates_ok else 0.0
        verdict = "pass" if gates_ok and conf >= self.threshold else "fail"
        feedback = [c for c in checks if not c["passed"]]
        return {"checks": checks, "confidence": conf, "threshold": self.threshold, "verdict": verdict,
                "gates_ok": gates_ok, "sandbox_wall_s": sbx["wall_s"] if sbx else 0.0,
                "feedback": [{"check": c["label"], "detail": c["detail"]} for c in feedback], **extra}


