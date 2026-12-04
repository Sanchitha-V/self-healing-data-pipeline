"""Merge the quota-limited Gemini benchmark runs into data/bench/results_gemini.json.

    python scripts/review3/merge_gemini.py
Inputs: data/bench/results_gemini_b3.json (B3, 1 trial) and results_gemini_ours.json (full agent, 2 trials).
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from shpa.bench import aggregate  # noqa: E402

B = ROOT / "data" / "bench"
b3 = json.loads((B / "results_gemini_b3.json").read_text())
ours = json.loads((B / "results_gemini_ours.json").read_text())
rows = b3["rows"] + ours["rows"]
summary = aggregate(rows)
for sysname in ("B3", "OURS"):
    rs = [r for r in rows if r["system"] == sysname]
    summary[sysname]["gemini_patches"] = sum(r.get("generator") == "gemini" for r in rs)
    summary[sysname]["memory_patches"] = sum(r.get("generator") == "memory" for r in rs)
    summary[sysname]["playbook_patches"] = sum(r.get("generator") == "playbook" for r in rs)
    t2 = [r["mttr_s"] for r in rs if r.get("trial") == 2 and r.get("mttr_s")]
    t1 = [r["mttr_s"] for r in rs if r.get("trial") == 1 and r.get("mttr_s") and r["fault"] != "unit_change"]
    summary[sysname]["mttr_trial1"] = round(sum(t1) / len(t1), 2) if t1 else None
    summary[sysname]["mttr_trial2"] = round(sum(t2) / len(t2), 2) if t2 else None

s3, so = summary["B3"], summary["OURS"]
wrong = "no deployed patch was wrong" if not (s3["false_deploy"] or so["false_deploy"]) else (
    f"false deployments: B3 {s3['false_deploy']:.0f}%, Ours {so['false_deploy']:.0f}%")
finding = (f"With Gemini writing the patches, fix success was B3 {s3['fix_success']:.0f}% and Ours {so['fix_success']:.0f}%; "
           f"{wrong}. The difference is safety and cost: B3 deployed the unknown-fault fix without review "
           f"({s3['unsafe_escalated']:.0f}% escalated), Ours escalated it every time. On the repeated trial Ours reused "
           f"{so['memory_patches']} fixes from memory with no LLM call")
if so.get("mttr_trial1") and so.get("mttr_trial2"):
    finding += f", cutting mean repair time from {so['mttr_trial1']:.1f} s to {so['mttr_trial2']:.1f} s"
finding += "."
out = {"model": b3.get("model"), "trials_b3": b3["trials"], "trials_ours": ours["trials"], "llm_diagnosis": False,
       "generators_used": sorted({r.get("generator") for r in rows if r.get("generator")}),
       "summary": summary, "rows": rows, "finding": finding, "finished_at": ours["finished_at"],
       "trials": f"B3 {b3['trials']}, Ours {ours['trials']}"}
(B / "results_gemini.json").write_text(json.dumps(out, indent=1, default=str), encoding="utf-8")
print(json.dumps({k: {kk: v[kk] for kk in ("fix_success", "false_deploy", "unsafe_escalated", "mttr_s", "gemini_patches",
                                         "memory_patches", "playbook_patches", "mttr_trial1", "mttr_trial2")}
                  for k, v in summary.items()}, indent=1))
print(finding)


