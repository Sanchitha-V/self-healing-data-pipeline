"""M6 - auto-documentation: a human-readable repair report for every incident."""
from __future__ import annotations

import datetime as dt
from pathlib import Path


def _ts(t: float | None) -> str:
    return dt.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M:%S") if t else "-"


def render(inc: dict) -> str:
    diag = inc.get("diagnosis") or {}
    patch = (inc.get("patches") or [{}])[-1]
    val = patch.get("validation") or {}
    canary = inc.get("canary") or {}
    lines = [
        f"# {inc['id']} - {inc.get('title', '')}",
        "",
        "| | |", "|---|---|",
        f"| Status | **{inc['status']}** |",
        f"| Fault class | `{inc.get('fault_class')}` (confidence {inc.get('classification', {}).get('confidence', 0):.2f}) |",
        f"| Opened | {_ts(inc.get('opened_at'))} (batch {inc.get('batch_id')}) |",
        f"| Closed | {_ts(inc.get('closed_at'))} |",
        f"| Time to detect | {inc.get('time_to_detect_ms', 0):.0f} ms after batch arrival |",
        f"| Time to repair | {inc['mttr_s']:.1f} s |" if inc.get("mttr_s") is not None else "| Time to repair | - |",
        f"| Deployed version | {('v' + str(inc['version'])) if inc.get('version') else '-'} |",
        "",
        "## What happened",
        diag.get("root_cause", "-"),
        "",
        diag.get("explanation", ""),
        "",
        f"**Origin:** {diag.get('origin', '-')}  ",
        f"**Blast radius:** {', '.join(diag.get('blast_radius', []))}  ",
        f"**Diagnosis source:** {diag.get('source', '-')}",
        "",
        "## Signals",
    ]
    for s in inc.get("signals", [])[:12]:
        lines.append(f"- `{s['kind']}` " + ", ".join(f"{k}={v}" for k, v in s.items() if k != "kind"))
    lines += ["", "## Similar past incidents"]
    if inc.get("retrieved"):
        for r in inc["retrieved"]:
            lines.append(f"- {r['incident_id']} ({r['fault_class']}, similarity {r['similarity']:.2f}): {r['patch_summary']}")
    else:
        lines.append("- none in memory")
    lines += ["", "## Fix", f"**{patch.get('summary', '-')}** (generator: {patch.get('generator', '-')})", "",
              patch.get("rationale", ""), "", "```diff", (patch.get("diff") or "").rstrip(), "```", "",
              "## Shadow validation",
              f"Confidence **{val.get('confidence', 0):.2f}** (threshold {val.get('threshold', 0):.2f}) "
              f"-> {val.get('verdict', '-')}", ""]
    for c in val.get("checks", []):
        lines.append(f"- [{'x' if c['passed'] else ' '}] {c['label']} - {c['detail']}")
    lines += ["", "## Rollout"]
    for h in canary.get("history", []):
        lines.append(f"- {h['pct']}% on batch {h['batch_id']}: {'ok' if h['ok'] else 'FAILED'} - {h['detail']}")
    if inc.get("backfill"):
        b = inc["backfill"]
        lines.append(f"- Backfill: replayed {b['partitions']} quarantined partition(s), {b['rows']} rows")
    if inc.get("escalation"):
        e = inc["escalation"]
        lines += ["", "## Human escalation", f"Reason: {e.get('reason')}", f"Decision: {e.get('decision', 'pending')}"]
    lines += ["", "---", "_Generated automatically by the self-healing pipeline agent._", ""]
    return "\n".join(lines)


def write(inc: dict, reports_dir: Path | None) -> str:
    md = render(inc)
    if reports_dir is not None:
        (reports_dir / f"{inc['id']}.md").write_text(md, encoding="utf-8")
    return md


