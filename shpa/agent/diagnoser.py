"""M3 - root-cause diagnosis.

Builds a structured evidence bundle (exception, schema diff against the upstream
contract, failed expectations, metric deltas vs baseline, sample payload,
lineage and blast radius), then asks the LLM for a root-cause hypothesis.
Without an LLM, a deterministic per-class explanation is produced from the
same evidence, so the downstream stages always receive a diagnosis.
"""
from __future__ import annotations

import json

from ..pipeline import contract
from ..pipeline.runner import DOWNSTREAM, LINEAGE
from .llm import GeminiClient, LLMError

LABEL = {n["id"]: n["label"] for n in LINEAGE}

SYSTEM = (
    "You are the diagnosis module of a self-healing data pipeline agent. "
    "Given structured evidence about a failed pipeline run, identify the single most likely root cause. "
    "Be specific and technical; reference column names and values from the evidence. "
    "Respond with JSON only."
)


def build_evidence(run: dict, detection: dict) -> dict:
    raw = run["_batch"].raw
    deltas = [s for s in detection["signals"] if s["kind"] == "metric_outlier"]
    failing_stage = "stg" if run.get("error") else "quality"
    drift = any(s["kind"] == "distribution_drift" for s in detection["signals"])
    origin = "source" if run["schema_diff"]["drifted"] or run["metrics"].get("dup_frac") or drift or \
        run["metrics"].get("late_frac") or run["metrics"].get("raw_null_passenger") else "stg"
    sample = raw.head(3).astype(str).to_dict("records")
    return {
        "batch_id": run["batch_id"],
        "failing_stage": LABEL[failing_stage],
        "exception": run.get("error"),
        "schema_diff": run["schema_diff"],
        "failed_expectations": contract.failures(run.get("expectations") or []),
        "metric_deltas": deltas,
        "distribution": detection.get("ks"),
        "anomaly_score": detection.get("anomaly_score"),
        "sample_rows": sample,
        "lineage": {
            "origin": LABEL[origin],
            "path": [LABEL[n] for n in ("source", "ingest", "contract", "stg")],
            "blast_radius": [LABEL[n] for n in DOWNSTREAM["stg"]],
        },
        "rows_quarantined": run["metrics"].get("quarantined_rows", 0),
    }


def _template(cls: str, ev: dict, cevid: dict) -> dict:
    if cls == "schema_rename":
        pairs = cevid.get("renames", [])
        txt = ", ".join(f"'{p['expected']}' -> '{p['observed']}'" for p in pairs)
        return {"root_cause": f"Upstream producer renamed column(s) {txt}.",
                "explanation": f"stg_trips raised {ev['exception']['type']} {ev['exception']['message']} because the "
                               f"contract column is missing; a new column with a near-identical name and compatible "
                               f"type appeared in the same payload.",
                "recommended_action": "Map the new column name back to the contract name inside stg_trips, "
                                      "keeping the old name working for backward compatibility."}
    if cls == "type_change":
        cols = cevid.get("columns", [])
        c = cols[0] if cols else {"column": "?", "sample": []}
        return {"root_cause": f"Upstream now sends '{c['column']}' as text instead of a number.",
                "explanation": f"Sample values {c.get('sample')} carry a unit suffix, so the float cast in stg_trips "
                               f"fails ({ev['exception']['message'] if ev.get('exception') else 'cast error'}).",
                "recommended_action": f"Parse the numeric part of '{c['column']}' before casting; accept both formats."}
    if cls == "null_spike":
        return {"root_cause": f"Upstream started sending null passenger_count for "
                              f"{cevid.get('null_frac', 0):.0%} of trips.",
                "explanation": "Raw payload already contains the nulls (origin: producer), so the not-null "
                               "expectation on the staging model fails and the batch is quarantined.",
                "recommended_action": "Impute passenger_count with the modal value and add an audit flag column."}
    if cls == "duplicate_keys":
        return {"root_cause": f"Upstream replayed records: {cevid.get('dup_frac', 0):.1%} of trip_ids are duplicates.",
                "explanation": "Duplicate trip_ids violate the primary-key uniqueness expectation and would "
                               "double-count revenue in mart_zone_hourly.",
                "recommended_action": "Deduplicate on trip_id in stg_trips, keeping the latest record."}
    if cls == "late_arriving":
        return {"root_cause": f"{cevid.get('late_frac', 0):.0%} of trips arrived after their batch window and "
                              f"were silently dropped.",
                "explanation": f"stg_trips filters rows outside the batch window; row retention fell to "
                               f"{cevid.get('retention', 0):.2f}. The trips are valid, just late.",
                "recommended_action": "Keep late trips (flag them) and let the fct upsert place them in their own hour."}
    if cls == "contract_change":
        obs = cevid.get("observed", {})
        return {"root_cause": "Upstream switched payment_type from integer codes to string labels.",
                "explanation": f"Observed values {obs.get('sample')} no longer match the code map in stg_trips, "
                               f"so payment_method becomes null for every row.",
                "recommended_action": "Translate the new labels back to the contract codes before mapping."}
    signals = [f["name"] for f in ev["failed_expectations"]]
    dist = ev.get("distribution") or {}
    return {"root_cause": "Anomaly does not match any fault class in the catalogue.",
            "explanation": f"Failed checks: {signals or 'none'}; fare distribution KS D={dist.get('D')}. "
                           f"The signal pattern is outside the agent's autonomy envelope.",
            "recommended_action": "Escalate to the on-call data engineer with evidence and a candidate patch."}


class Diagnoser:
    def __init__(self, llm: GeminiClient | None):
        self.llm = llm

    def diagnose(self, classification: dict, evidence: dict, use_llm: bool = True) -> dict:
        cls = classification["fault_class"]
        base = _template(cls, evidence, classification.get("evidence", {}))
        base.update({"fault_class": cls, "confidence": classification["confidence"],
                     "origin": evidence["lineage"]["origin"], "blast_radius": evidence["lineage"]["blast_radius"],
                     "source": "rules"})
        if not (use_llm and self.llm and self.llm.available):
            return base
        prompt = (
            "Evidence from the failed run (JSON):\n"
            + json.dumps({k: v for k, v in evidence.items() if k != "sample_rows"}, default=str, indent=1)[:9000]
            + "\n\nSample raw rows:\n" + json.dumps(evidence["sample_rows"], default=str)[:1500]
            + f"\n\nRule-based classifier says: {cls} (confidence {classification['confidence']}).\n"
            "Return JSON with keys: root_cause (one sentence), explanation (2-3 sentences citing the evidence), "
            "recommended_action (one sentence), confidence (0-1 float), agrees_with_classifier (bool)."
        )
        try:
            data, latency = self.llm.generate_json(SYSTEM, prompt, temperature=0.1, max_output_tokens=4096)
            for key in ("root_cause", "explanation", "recommended_action"):
                if isinstance(data.get(key), str) and data[key].strip():
                    base[key] = data[key].strip()
            base["llm_confidence"] = data.get("confidence")
            base["agrees_with_classifier"] = data.get("agrees_with_classifier")
            base["source"] = "gemini"
            base["latency_s"] = round(latency, 2)
        except LLMError as exc:
            base["llm_error"] = str(exc)[:200]
        return base


