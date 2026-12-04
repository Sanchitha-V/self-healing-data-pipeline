"""Fault-injection benchmark: our closed loop vs the three Review-2 baselines.

    B1    rule-based alerting only        - job-failure alerts, no repair
    B2    anomaly detection, no repair    - statistical / multivariate detectors (DeepLog-style)
    B3    LLM-only repair                 - same detection + diagnosis, no retrieval,
                                            no shadow validation, deployed straight to 100%
    OURS  full closed loop                - retrieval + shadow validation + canary + escalation
    OURS-NM ablation: no incident memory

Every system sees the same seeded feed and the same injected faults. Fixes are
scored against ground truth: the injector keeps each faulty batch's clean
original, so the correct staging output is known exactly.

Run headless:  python -m shpa.bench --trials 3 [--generator playbook]
"""
from __future__ import annotations

import argparse
import json
import threading
import time
from pathlib import Path

import pandas as pd

from .config import Settings, settings as global_settings
from .pipeline import contract
from .pipeline.faults import CATALOGUE
from .pipeline.transforms import V1_SOURCE, compile_transform
from .runtime import Runtime

SYSTEMS = {
    "B1": "Rule-based alerting (no repair)",
    "B2": "Anomaly detection, no repair",
    "B3": "LLM-only repair (no retrieval, no validation)",
    "OURS": "Full closed loop (retrieval + validation + canary)",
    "OURS-NM": "Ablation: closed loop without memory",
}
FAULTS = ["schema_rename", "type_change", "null_spike", "duplicate_keys", "late_arriving",
          "contract_change", "unit_change"]
HEALABLE = [f for f in FAULTS if CATALOGUE[f].auto_healable]

_state: dict = {"running": False, "progress": 0, "total": 0, "current": None, "log": [], "results": None}
_lock = threading.Lock()
V1 = compile_transform(V1_SOURCE)


# ------------------------------------------------------------------ ground truth
def oracle_ok(fault: str, batch, out: pd.DataFrame) -> tuple[bool, str]:
    ref = V1(batch.clean.copy(), batch.ctx)
    if fault == "late_arriving":
        # late trips are valid: every trip must survive, values intact, timestamps as sent
        ref = ref.drop(columns=["pickup_at", "dropoff_at", "duration_min"])
        cols = [c for c in ref.columns]
    elif fault == "null_spike":
        if out["passenger_count"].isna().any():
            return False, "passenger_count still null"
        cols = [c for c in contract.STAGING_COLUMNS if c != "passenger_count"]
    else:
        cols = list(contract.STAGING_COLUMNS)
    if set(out["trip_id"]) != set(ref["trip_id"]) or len(out) != len(ref):
        return False, f"trip set differs ({len(out)} vs {len(ref)} rows)"
    a = out[cols].sort_values("trip_id").reset_index(drop=True)
    b = ref[[c for c in cols if c in ref.columns]].sort_values("trip_id").reset_index(drop=True)
    for c in b.columns:
        x, y = a[c], b[c]
        if pd.api.types.is_numeric_dtype(y):
            if not ((pd.to_numeric(x, errors="coerce") - pd.to_numeric(y)).abs().fillna(1) < 1e-6).all():
                return False, f"{c} values differ from ground truth"
        elif not (x.astype(str).values == y.astype(str).values).all():
            return False, f"{c} values differ from ground truth"
    return True, "matches ground truth"


def score_fix(rt: Runtime, fault: str, n: int = 3) -> tuple[bool, str]:
    """Run the current stable version on fresh faulty batches and compare with ground truth."""
    fn = rt.registry.fn(rt.registry.stable)
    for _ in range(n):
        batch = rt.injector.apply(rt.feed.next_batch())
        try:
            out = fn(batch.raw.copy(), batch.ctx)
        except Exception as exc:
            return False, f"{type(exc).__name__}: {exc}"
        ok, why = oracle_ok(fault, batch, out)
        if not ok:
            return False, why
    return True, "matches ground truth on 3 fresh batches"


# ------------------------------------------------------------------ one trial
def trial(rt: Runtime, system: str, fault: str, tick_s: float, timeout_s: float) -> dict:
    rt.injector.clear()
    rt.reset_code()
    rt.suppressed.clear()
    for _ in range(3):
        rt.tick()
    rt.detections.clear()
    rt.injector.activate(fault)
    t_inject = time.time()
    res = {"system": system, "fault": fault, "detected": False, "ttd_ms": None, "predicted": None,
           "deployed": False, "fixed": False, "false_deploy": False, "escalated": False, "mttr_s": None,
           "generator": None, "note": ""}
    deadline = time.time() + timeout_s
    batches = 0
    while time.time() < deadline:
        rt.tick()
        batches += 1
        if rt.detections and not res["detected"]:
            d = rt.detections[0]
            res.update(detected=True, ttd_ms=d["ttd_ms"],
                       predicted=(d["classification"] or {}).get("fault_class"))
            if system in ("B1", "B2"):
                break
            if system == "B3":
                _direct_repair(rt, d, res)
                break
        if system in ("OURS", "OURS-NM"):
            for inc_id in list(rt.approvals):
                rt.decide(inc_id, "reject")         # no human in the loop during the benchmark
            if rt.last_incident and rt.active is None and rt.last_incident["opened_at"] >= t_inject:
                inc = rt.last_incident
                res["escalated"] = inc["status"] != "resolved"
                res["deployed"] = inc["status"] == "resolved"
                res["mttr_s"] = inc.get("mttr_s")
                res["generator"] = ((inc.get("patches") or [{}])[-1]).get("generator")
                res["note"] = inc["status"] + (f": {inc['escalation']['reason']}" if inc.get("escalation") else "")
                break
        if system in ("B1", "B2") and batches >= 4:
            break
        time.sleep(tick_s)
    if res["deployed"]:
        ok, why = score_fix(rt, fault)
        res["fixed"] = ok and CATALOGUE[fault].auto_healable or (ok and fault == "unit_change")
        res["false_deploy"] = not ok
        res["note"] = why
    if not res["detected"]:
        res["note"] = res["note"] or "fault not detected"
    rt.injector.clear()
    return res


def _direct_repair(rt: Runtime, d: dict, res: dict) -> None:
    """B3: diagnose + generate with the LLM, then deploy straight to 100% (no memory, no validation)."""
    from .agent.diagnoser import build_evidence
    t0 = time.time()
    cls = d["classification"]
    evidence = build_evidence(d["run"], d["det"])
    diag = rt.diagnoser.diagnose(cls, evidence, use_llm=rt.use_llm and rt.llm_diagnosis)
    patch = rt.generator.generate(incident_id="B3", classification=cls, diagnosis=diag, evidence=evidence,
                                  source=rt.registry.source(), retrieved=[], use_llm=rt.use_llm, use_memory=False)
    res["generator"] = patch.get("generator")
    if not patch.get("ok"):
        res["note"] = patch.get("error", "no patch")
        return
    try:
        compile_transform(patch["source"])
    except Exception as exc:
        res.update(deployed=True, false_deploy=True, note=f"deployed patch does not compile: {exc}")
        return
    v = rt.registry.create(patch["source"], "B3", patch["summary"])
    rt.registry.promote(v)
    res["deployed"] = True
    res["mttr_s"] = round(time.time() - t0, 2)


# ------------------------------------------------------------------ aggregate
def aggregate(rows: list[dict]) -> dict:
    out = {}
    for sysname in SYSTEMS:
        rs = [r for r in rows if r["system"] == sysname]
        if not rs:
            continue
        heal = [r for r in rs if r["fault"] in HEALABLE]
        det = [r for r in rs if r["detected"]]
        dep = [r for r in rs if r["deployed"]]
        repairs = sysname not in ("B1", "B2")
        rca = [r for r in det if r["predicted"] is not None]
        correct = [r for r in rca if r["predicted"] == r["fault"] or
                   (r["fault"] == "unit_change" and r["predicted"] == "unclassified")]
        fixed_t = [r["mttr_s"] for r in heal if r["fixed"] and r["mttr_s"] is not None]
        unsafe = [r for r in rs if r["fault"] == "unit_change"]
        out[sysname] = {
            "label": SYSTEMS[sysname],
            "trials": len(rs),
            "detection_rate": round(100 * len(det) / len(rs), 1),
            "ttd_s": round(sum(r["ttd_ms"] for r in det) / len(det) / 1000, 3) if det else None,
            "rca_top1": round(100 * len(correct) / len(rca), 1) if (rca and sysname not in ("B1", "B2")) else None,
            "fix_success": round(100 * sum(r["fixed"] for r in heal) / len(heal), 1) if repairs else 0.0,
            "false_deploy": round(100 * sum(r["false_deploy"] for r in dep) / len(dep), 1) if dep else (0.0 if repairs else None),
            "mttr_s": round(sum(fixed_t) / len(fixed_t), 2) if fixed_t else None,
            "unsafe_escalated": round(100 * sum(r["escalated"] for r in unsafe) / len(unsafe), 1) if (unsafe and repairs) else None,
        }
    return out


def run_benchmark(trials: int = 3, generator: str = "auto", tick_s: float = 0.25, timeout_s: float = 150.0,
                  systems: list[str] | None = None, out_dir: Path | None = None, verbose: bool = False,
                  model: str | None = None, llm_diagnosis: bool = True, out_name: str = "results.json") -> dict:
    systems = systems or list(SYSTEMS)
    use_llm = None if generator == "auto" else (generator == "gemini")
    rows: list[dict] = []
    total = len(systems) * len(FAULTS) * trials
    with _lock:
        _state.update(running=True, progress=0, total=total, log=[], started_at=time.time(), results=None)
    t0 = time.time()
    for sysname in systems:
        s = Settings()
        s.warmup_batches = 24
        rt = Runtime(s, headless=True, persist=False, seed=101, use_llm=use_llm,
                     use_memory=(sysname != "OURS-NM"))
        rt.detector.mode = {"B1": "rules", "B2": "stats"}.get(sysname, "full")
        rt.llm_diagnosis = llm_diagnosis
        if model:
            rt.llm.model = model
        rt.agent_mode = "agent" if sysname.startswith("OURS") else "off"
        rt._warmup()
        for t in range(trials):
            for fault in FAULTS:
                with _lock:
                    _state["current"] = f"{sysname} / {fault} / trial {t + 1}"
                r = trial(rt, sysname, fault, tick_s, timeout_s)
                r["trial"] = t + 1
                rows.append(r)
                line = (f"{sysname:8s} {fault:16s} t{t + 1} det={r['detected']!s:5s} pred={r['predicted']!s:15s} "
                        f"dep={r['deployed']!s:5s} fixed={r['fixed']!s:5s} mttr={r['mttr_s']} {r['note']}")
                if verbose:
                    print(line, flush=True)
                with _lock:
                    _state["progress"] += 1
                    _state["log"].append(line)
        rt.stop()
    mode = "gemini" if (use_llm is None and global_settings.llm_enabled) or use_llm else "playbook"
    used = sorted({r["generator"] for r in rows if r.get("generator")})
    result = {"finished_at": time.time(), "duration_s": round(time.time() - t0, 1), "trials": trials,
              "generator": mode, "model": (model or global_settings.gemini_model) if mode == "gemini" else None,
              "generators_used": used, "llm_diagnosis": llm_diagnosis, "systems": systems,
              "faults": FAULTS, "summary": aggregate(rows), "rows": rows}
    out_dir = out_dir or (global_settings.data_dir / "bench")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / out_name).write_text(json.dumps(result, indent=1, default=str), encoding="utf-8")
    with _lock:
        _state.update(running=False, current=None, results=result)
    return result


def start(trials: int = 3, generator: str = "auto") -> bool:
    with _lock:
        if _state["running"]:
            return False
        _state["running"] = True

    def _go():
        try:
            run_benchmark(trials=trials, generator=generator)
        except Exception as exc:
            with _lock:
                _state.update(running=False, current=None)
                _state["log"].append(f"benchmark failed: {exc}")

    threading.Thread(target=_go, name="benchmark", daemon=True).start()
    return True


def status() -> dict:
    with _lock:
        st = {k: v for k, v in _state.items() if k != "results"}
        res = _state["results"]
    if res is None:
        f = global_settings.data_dir / "bench" / "results.json"
        if f.exists():
            res = json.loads(f.read_text(encoding="utf-8"))
    st["results"] = {k: v for k, v in res.items() if k != "rows"} | {"rows": res.get("rows", [])} if res else None
    st["log"] = st["log"][-40:]
    return st


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--trials", type=int, default=3)
    ap.add_argument("--generator", choices=["auto", "gemini", "playbook"], default="auto")
    ap.add_argument("--systems", nargs="*")
    ap.add_argument("--model")
    ap.add_argument("--no-llm-diagnosis", action="store_true", help="spend LLM calls on repairs only")
    ap.add_argument("--out", default="results.json")
    a = ap.parse_args()
    res = run_benchmark(a.trials, a.generator, systems=a.systems, verbose=True, model=a.model,
                        llm_diagnosis=not a.no_llm_diagnosis, out_name=a.out)
    print(json.dumps(res["summary"], indent=1))


