"""M4 - repair generation.

Produces a new version of stg_trips that fixes the diagnosed fault. Three paths:

  memory   - exact recurrence: a fix stored in memory was written against the very
             same base code, so it is reused as-is (no LLM call).
  gemini   - the LLM rewrites stg_trips given the diagnosis, evidence, staging
             contract, retrieved incident-fix pairs and (on retry) the validator's
             feedback from the previous attempt.
  playbook - deterministic, parameterised repair templates per fault class.
             Used when no API key is configured, or if the LLM call fails.

Whatever the path, the output is just a candidate: M5 must validate it.
"""
from __future__ import annotations

import difflib
import json
import re
import time

from ..pipeline import contract
from ..pipeline.transforms import unified_diff
from .llm import GeminiClient, LLMError

SYSTEM = (
    "You are the repair module of a self-healing data pipeline agent. You patch a pandas staging "
    "transform so it handles a diagnosed upstream fault while preserving its contract. Rules: "
    "(1) keep the signature `def transform(raw: pd.DataFrame, ctx: dict) -> pd.DataFrame`; "
    "(2) only import pandas, numpy, re, math, datetime; no I/O, no network, no eval/exec; "
    "(3) make the smallest change that fixes the fault and stay backward compatible with the old upstream "
    "format; (4) mark changed lines with a comment `# [auto-heal <incident id>] <why>`; "
    "(5) the input may use pandas 3 string dtypes, so test types with pd.api.types, not `== object`; "
    "(6) return the COMPLETE new module source. Answer in exactly this format: a line `SUMMARY: <one line>`, "
    "a line `RATIONALE: <two sentences>`, then the full module in one ```python fenced block and nothing after it."
)


# ---------------------------------------------------------------------------------
# source editing helpers for the playbook
# ---------------------------------------------------------------------------------
def _insert_after_def(src: str, block: list[str]) -> str:
    lines = src.splitlines()
    for i, ln in enumerate(lines):
        if ln.startswith("def transform("):
            return "\n".join(lines[: i + 1] + ["    " + b if b else "" for b in block] + lines[i + 1:]) + "\n"
    raise ValueError("transform() not found")


def _insert_before_return(src: str, block: list[str]) -> str:
    lines = src.splitlines()
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].strip().startswith("return out"):
            return "\n".join(lines[:i] + ["    " + b if b else "" for b in block] + lines[i:]) + "\n"
    raise ValueError("return statement not found")


def _tag(inc: str) -> str:
    return f"# [auto-heal {inc}]"


def playbook(cls: str, inc: str, evidence: dict, cevid: dict, source: str) -> tuple[str, str]:
    """Return (new_source, summary) for a known class, or raise ValueError."""
    t = _tag(inc)
    if cls == "schema_rename":
        pairs = cevid.get("renames") or []
        if not pairs:
            raise ValueError("no rename pairs in evidence")
        block = [f"{t} upstream renamed columns; map them back to contract names"]
        mapping = {p["observed"]: p["expected"] for p in pairs}
        block += [f"_renamed = {json.dumps(mapping)}",
                  "raw = raw.rename(columns={k: v for k, v in _renamed.items()",
                  "                          if k in raw.columns and v not in raw.columns})", ""]
        return _insert_after_def(source, block), "Map renamed upstream columns " + \
            ", ".join(f"{k} -> {v}" for k, v in mapping.items())
    if cls == "type_change":
        cols = [c["column"] for c in cevid.get("columns", [])]
        if not cols:
            raise ValueError("no changed columns")
        block = [f"{t} upstream sends numeric columns as unit-suffixed text; parse the number"]
        for c in cols:
            block += [f'if "{c}" in raw.columns and not pd.api.types.is_numeric_dtype(raw["{c}"]):',
                      f'    raw = raw.assign({c}=pd.to_numeric(',
                      f'        raw["{c}"].astype(str).str.extract(r"([-+]?\\d*\\.?\\d+)")[0], errors="coerce"))']
        block.append("")
        return _insert_after_def(source, block), f"Parse numeric value out of text-typed {', '.join(cols)}"
    if cls == "null_spike":
        col = cevid.get("column", "passenger_count")
        block = [f"{t} upstream sends null {col}; impute the modal value and keep an audit flag",
                 f'out["{col}_imputed"] = out["{col}"].isna()',
                 f'_mode = out["{col}"].mode()',
                 f'out["{col}"] = out["{col}"].fillna(int(_mode.iloc[0]) if len(_mode) else 1)', ""]
        return _insert_before_return(source, block), f"Impute null {col} with batch mode (+ audit flag)"
    if cls == "duplicate_keys":
        block = [f"{t} upstream replays records; keep the latest row per trip_id",
                 'out = out.drop_duplicates(subset="trip_id", keep="last")', ""]
        return _insert_before_return(source, block), "Deduplicate replayed records on trip_id"
    if cls == "late_arriving":
        pat = re.compile(r'^(\s*)out = out\[\(out\["pickup_at"\] >= start\) & \(out\["pickup_at"\] < end\)\]\s*$', re.M)
        if not pat.search(source):
            raise ValueError("window filter not found")
        repl = (f'\\1{t} keep late-arriving trips (flagged); fct upsert files them under their own hour\n'
                '\\1out["is_late"] = out["pickup_at"] < start\n'
                '\\1out = out[out["pickup_at"] < end]')
        return pat.sub(repl, source, count=1), "Keep late-arriving trips instead of dropping them"
    if cls == "contract_change":
        labels = cevid.get("values") or (cevid.get("observed") or {}).get("sample", [])
        codes = {1: "card", 2: "cash", 3: "no_charge", 4: "dispute"}   # mirrors PAYMENT_METHODS in stg_trips
        mapping = {}
        for lab in sorted(set(labels)):
            norm = lab.lower().replace("-", "_").replace(" ", "_")
            best = max(codes.items(), key=lambda kv: (kv[1] == norm, kv[1] in norm,
                                                        difflib.SequenceMatcher(None, kv[1], norm).ratio()))
            if best[1] == norm or best[1] in norm or difflib.SequenceMatcher(None, best[1], norm).ratio() > 0.7:
                mapping[lab] = best[0]
        if not mapping:
            raise ValueError("could not infer label mapping")
        block = [f"{t} upstream switched payment_type to string labels; translate back to codes",
                 'if not pd.api.types.is_numeric_dtype(raw["payment_type"]):',
                 f'    raw = raw.assign(payment_type=raw["payment_type"].map({json.dumps(mapping)}))', ""]
        return _insert_after_def(source, block), "Translate payment_type labels " + json.dumps(mapping)
    if cls == "unclassified":
        dist = evidence.get("distribution") or {}
        block = [f"# [candidate {inc}] money columns look ~100x baseline (cents instead of dollars?)",
                 'if pd.to_numeric(raw["fare_amount"], errors="coerce").median() > 200:',
                 '    raw = raw.assign(**{c: pd.to_numeric(raw[c], errors="coerce") / 100.0',
                 '                        for c in ("fare_amount", "tip_amount", "total_amount") if c in raw.columns})',
                 ""]
        return _insert_after_def(source, block), \
            f"Candidate only: rescale money columns from cents (KS D={dist.get('D')})"
    raise ValueError(f"no playbook entry for {cls}")


def parse_code_reply(text: str) -> tuple[str, str, str]:
    """Split an LLM reply into (summary, rationale, module source); ValueError if the code is missing or cut off."""
    m = re.search(r"```(?:python|py)?\s*\n(.*?)```", text, re.S)
    if not m:
        raise ValueError("reply has no complete ```python block (possibly cut off)")
    src = m.group(1).replace("\r\n", "\n").rstrip() + "\n"
    if "def transform" not in src:
        raise ValueError("code block does not define transform()")
    try:
        compile(src, "candidate", "exec")
    except SyntaxError as exc:
        raise ValueError(f"code block does not compile: {exc.msg} (line {exc.lineno})") from exc
    head = text[: m.start()]
    sm = re.search(r"SUMMARY:\s*(.+)", head)
    rm = re.search(r"RATIONALE:\s*(.+?)(?:\n\s*\n|$)", head, re.S)
    return ((sm.group(1).strip()[:200] if sm else ""), (rm.group(1).strip()[:600] if rm else ""), src)


class RepairGenerator:
    def __init__(self, llm: GeminiClient | None):
        self.llm = llm

    def generate(self, *, incident_id: str, classification: dict, diagnosis: dict, evidence: dict,
                 source: str, retrieved: list[dict], use_llm: bool, use_memory: bool = True,
                 feedback: dict | None = None, signature: str | None = None) -> dict:
        cls = classification["fault_class"]
        t0 = time.perf_counter()

        # 1) exact recurrence -> reuse the stored fix
        if use_memory and not feedback:
            for hit in retrieved:
                # exact recurrence only: same fault signature, same base code, fix proven in production
                if (hit["fault_class"] == cls and hit["outcome"] == "promoted" and hit.get("patch_source")
                        and hit.get("base_source") == source
                        and (hit.get("signature") == signature if signature else hit["similarity"] >= 0.8)):
                    return self._patch(source, hit["patch_source"], f"Reused fix from {hit['incident_id']}: "
                                       f"{hit['patch_summary']}", "memory", t0,
                                       rationale=f"Exact recurrence of {hit['incident_id']} "
                                                 f"(similarity {hit['similarity']:.2f}) on identical base code.")

        # 2) LLM
        llm_error = None
        if use_llm and self.llm and self.llm.available:
            try:
                return self._gemini(incident_id, classification, diagnosis, evidence, source,
                                    retrieved, feedback, t0)
            except (LLMError, ValueError, KeyError) as exc:
                llm_error = f"{type(exc).__name__}: {str(exc)[:200]}"

        # 3) playbook
        try:
            new_src, summary = playbook(cls, incident_id, evidence, classification.get("evidence", {}), source)
        except ValueError as exc:
            return {"ok": False, "error": f"no repair available: {exc}", "generator": "playbook",
                    "llm_error": llm_error, "latency_s": round(time.perf_counter() - t0, 3)}
        patch = self._patch(source, new_src, summary, "playbook", t0,
                            rationale=f"Deterministic repair template for fault class '{cls}'.")
        if llm_error:
            patch["llm_error"] = llm_error
        return patch

    def _patch(self, base: str, new: str, summary: str, generator: str, t0: float, rationale: str = "") -> dict:
        return {"ok": True, "source": new, "summary": summary, "rationale": rationale,
                "generator": generator, "diff": unified_diff(base, new),
                "latency_s": round(time.perf_counter() - t0, 3)}

    def _gemini(self, inc, classification, diagnosis, evidence, source, retrieved, feedback, t0) -> dict:
        examples = [
            {"incident": h["incident_id"], "fault_class": h["fault_class"], "similarity": h["similarity"],
             "fix_summary": h["patch_summary"], "diff": h["diff"][:1800]}
            for h in retrieved[:2] if h.get("diff")
        ]
        ev = {k: v for k, v in evidence.items() if k in
              ("failing_stage", "exception", "schema_diff", "failed_expectations", "metric_deltas", "distribution")}
        prompt = "\n".join([
            f"Incident id: {inc}",
            f"Fault class: {classification['fault_class']} (classifier confidence {classification['confidence']})",
            f"Diagnosis: {diagnosis['root_cause']} {diagnosis['explanation']}",
            f"Recommended action: {diagnosis['recommended_action']}",
            "Evidence (JSON):", json.dumps(ev, default=str)[:6000],
            "Sample raw rows:", json.dumps(evidence.get("sample_rows", []), default=str)[:1500],
            "Staging contract columns: " + ", ".join(contract.STAGING_COLUMNS),
            "Staging expectations: " + "; ".join(e.name for e in contract.STAGING_EXPECTATIONS),
            "Similar past incidents and the fixes that resolved them (JSON):" if examples else
            "No similar past incidents in memory.",
            json.dumps(examples, indent=1) if examples else "",
            ("Your previous attempt FAILED shadow validation. Validator feedback (JSON):\n"
             + json.dumps(feedback, default=str)[:3000]) if feedback else "",
            "Current stg_trips source:", "```python", source, "```",
            "Answer with SUMMARY:, RATIONALE:, then the complete module in one ```python block.",
        ])
        text, latency = self.llm.generate_text(SYSTEM, prompt, temperature=0.2, max_output_tokens=16384,
                                               check=parse_code_reply)
        summary, rationale, new_src = parse_code_reply(text)
        patch = self._patch(source, new_src, summary or "LLM-generated repair", "gemini", t0, rationale=rationale)
        patch["llm_latency_s"] = round(latency, 2)
        patch["examples_used"] = [e["incident"] for e in examples]
        return patch


