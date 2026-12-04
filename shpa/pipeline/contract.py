"""Data contracts.

Two contracts guard the pipeline:
  * the UPSTREAM contract  - what the producer promised to send (raw payload)
  * the STAGING contract   - what downstream models (fct_trips, marts, BI) rely on

Expectations follow Great Expectations' vocabulary (expect_column_values_to_be_unique,
..._not_be_null, ..._be_in_set, ..._be_between) so they can be ported to a GE suite.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

UPSTREAM_CONTRACT: dict[str, str] = {
    "trip_id": "string", "vendor_id": "int", "pickup_ts": "string", "dropoff_ts": "string",
    "passenger_count": "int", "trip_distance": "float", "pickup_zone": "string",
    "dropoff_zone": "string", "payment_type": "int", "fare_amount": "float",
    "tip_amount": "float", "total_amount": "float",
}

STAGING_COLUMNS = [
    "trip_id", "vendor_id", "pickup_at", "dropoff_at", "passenger_count", "trip_distance_mi",
    "pickup_zone", "dropoff_zone", "payment_method", "fare_usd", "tip_usd", "total_usd", "duration_min",
]
PAYMENT_METHODS = ["card", "cash", "no_charge", "dispute"]


def type_family(s: pd.Series) -> str:
    kind = s.dtype.kind
    if kind in "iu":
        return "int"
    if kind == "f":
        # float column that only holds whole numbers (or NaN) is int-compatible
        return "float"
    if kind == "b":
        return "bool"
    if kind == "M":
        return "datetime"
    return "string"


def _compatible(expected: str, observed: str) -> bool:
    numeric = {"int", "float"}
    return expected == observed or (expected in numeric and observed in numeric)


def schema_diff(raw: pd.DataFrame, contract: dict[str, str] = UPSTREAM_CONTRACT) -> dict:
    cols = list(raw.columns)
    missing = [c for c in contract if c not in cols]
    added = [c for c in cols if c not in contract]
    changed = []
    for c, expected in contract.items():
        if c in cols:
            observed = type_family(raw[c])
            if not _compatible(expected, observed):
                sample = raw[c].dropna().head(3).tolist()
                changed.append({"column": c, "expected": expected, "observed": observed,
                                "sample": [str(v) for v in sample]})
    added_info = [{"column": c, "observed": type_family(raw[c]),
                   "sample": [str(v) for v in raw[c].dropna().head(3).tolist()]} for c in added]
    return {"missing": missing, "added": added_info, "type_changed": changed,
            "drifted": bool(missing or added or changed)}


@dataclass
class Expectation:
    name: str
    kind: str
    column: str | None = None
    max_frac: float = 0.0
    values: tuple = ()
    lo: float | None = None
    hi: float | None = None
    blocking: bool = True


STAGING_EXPECTATIONS: list[Expectation] = [
    Expectation("expect_table_columns_to_match_set", "columns"),
    Expectation("expect_column_values_to_be_unique[trip_id]", "unique", "trip_id"),
    Expectation("expect_column_values_to_not_be_null[trip_id]", "not_null", "trip_id"),
    Expectation("expect_column_values_to_not_be_null[pickup_at]", "not_null", "pickup_at"),
    Expectation("expect_column_values_to_not_be_null[passenger_count]", "not_null", "passenger_count", max_frac=0.01),
    Expectation("expect_column_values_to_not_be_null[payment_method]", "not_null", "payment_method"),
    Expectation("expect_column_values_to_be_in_set[payment_method]", "in_set", "payment_method",
                values=tuple(PAYMENT_METHODS)),
    Expectation("expect_column_values_to_be_between[fare_usd]", "between", "fare_usd", max_frac=0.005, lo=0, hi=500),
    Expectation("expect_column_values_to_be_between[trip_distance_mi]", "between", "trip_distance_mi",
                max_frac=0.005, lo=0, hi=100),
    Expectation("expect_column_values_to_be_between[duration_min]", "between", "duration_min",
                max_frac=0.005, lo=0, hi=600),
    Expectation("expect_row_retention_to_be_between[0.98,1.0]", "retention", lo=0.98, hi=1.0),
]


def _result(e: Expectation, passed: bool, observed, detail: str) -> dict:
    d = {"name": e.name, "kind": e.kind, "column": e.column, "passed": bool(passed),
         "observed": observed, "blocking": e.blocking, "detail": detail}
    return d


def evaluate(out: pd.DataFrame, raw: pd.DataFrame) -> list[dict]:
    """Run the staging expectation suite on a transform output."""
    results = []
    n = len(out)
    for e in STAGING_EXPECTATIONS:
        if e.kind == "columns":
            missing = [c for c in STAGING_COLUMNS if c not in out.columns]
            results.append(_result(e, not missing, len(STAGING_COLUMNS) - len(missing),
                                   f"missing {missing}" if missing else "all contract columns present"))
            continue
        if e.kind == "retention":
            key = raw["trip_id"] if "trip_id" in raw.columns else None
            denom = key.nunique() if key is not None else len(raw)
            ratio = n / denom if denom else 1.0
            ok = e.lo <= ratio <= e.hi + 1e-9
            results.append(_result(e, ok, round(ratio, 4),
                                   f"{n} rows out / {denom} distinct trips in"))
            continue
        if e.column not in out.columns:
            results.append(_result(e, False, None, f"column {e.column} missing"))
            continue
        s = out[e.column]
        if e.kind == "unique":
            dup = int(s.duplicated().sum())
            results.append(_result(e, dup == 0, dup, f"{dup} duplicate {e.column} values"))
        elif e.kind == "not_null":
            frac = float(s.isna().mean()) if n else 0.0
            results.append(_result(e, frac <= e.max_frac + 1e-12, round(frac, 4),
                                   f"null fraction {frac:.1%} (max {e.max_frac:.0%})"))
        elif e.kind == "in_set":
            bad = s.dropna()[~s.dropna().isin(e.values)]
            frac = len(bad) / n if n else 0.0
            sample = [str(v) for v in bad.unique()[:3]]
            results.append(_result(e, len(bad) == 0, round(frac, 4),
                                   f"{len(bad)} values outside set" + (f" e.g. {sample}" if sample else "")))
        elif e.kind == "between":
            num = pd.to_numeric(s, errors="coerce")
            if not np.issubdtype(np.asarray(num).dtype, np.number):
                results.append(_result(e, False, None, "non-numeric column"))
                continue
            viol = ((num < e.lo) | (num > e.hi) | num.isna()).mean() if n else 0.0
            results.append(_result(e, viol <= e.max_frac, round(float(viol), 4),
                                   f"{viol:.1%} outside [{e.lo}, {e.hi}]; median {num.median():.2f}"))
    return results


def passed(results: list[dict]) -> bool:
    return all(r["passed"] for r in results if r["blocking"])


def failures(results: list[dict]) -> list[dict]:
    return [r for r in results if not r["passed"]]


def contract_doc() -> dict:
    return {
        "upstream": UPSTREAM_CONTRACT,
        "staging_columns": STAGING_COLUMNS,
        "expectations": [asdict(e) for e in STAGING_EXPECTATIONS],
    }


