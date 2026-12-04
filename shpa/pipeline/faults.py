"""Fault-injection harness (after AIOpsLab's inject-and-observe methodology).

Each fault mutates the upstream payload the way a real upstream change would.
The clean payload is kept on the batch, so experiments always have ground truth.
"""
from __future__ import annotations

import threading
from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from .source import Batch


@dataclass(frozen=True)
class FaultSpec:
    key: str
    title: str
    category: str          # schema | quality | contract | freshness | semantic | drill
    description: str
    symptom: str           # how it shows up in the pipeline
    auto_healable: bool    # in the agent's fault catalogue?
    severity: str = "high"


CATALOGUE: dict[str, FaultSpec] = {f.key: f for f in [
    FaultSpec("schema_rename", "Column rename", "schema",
              "Upstream renames a column in its payload (e.g. fare_amount -> fare_amt).",
              "Hard failure: staging transform raises KeyError.", True, "critical"),
    FaultSpec("type_change", "Type change", "schema",
              "trip_distance arrives as a unit-suffixed string (\"3.21 mi\") instead of a float.",
              "Hard failure: cast to float raises ValueError.", True, "critical"),
    FaultSpec("null_spike", "Null spike", "quality",
              "40% of passenger_count values arrive null after an upstream app release.",
              "Silent: rows load, but the not-null expectation on passenger_count fails.", True),
    FaultSpec("duplicate_keys", "Duplicate keys", "quality",
              "Upstream retry storm replays ~15% of records with the same trip_id.",
              "Silent: uniqueness expectation on trip_id fails; revenue double-counted.", True),
    FaultSpec("late_arriving", "Late-arriving data", "freshness",
              "~35% of trips arrive 1-3 days after pickup (offline devices syncing late).",
              "Silent data loss: window filter drops late trips; row retention collapses.", True),
    FaultSpec("contract_change", "Upstream contract change", "contract",
              "payment_type switches from integer codes (1-4) to string labels (\"credit_card\").",
              "Silent: code map yields nulls; accepted-values expectation fails.", True),
    FaultSpec("unit_change", "Unannounced unit change", "semantic",
              "Money columns switch from dollars to cents without notice. Not in the fault catalogue.",
              "Distribution drift + range violation; class unknown -> human escalation.", False, "high"),
    FaultSpec("canary_regression", "Canary regression drill", "drill",
              "Drill: degrades the canary partition during the next rollout to exercise auto-rollback.",
              "Canary health gate fails -> automatic rollback.", False, "medium"),
]}

RENAME_VARIANTS = [("fare_amount", "fare_amt"), ("tip_amount", "tip_amt"), ("total_amount", "amount_total")]
PAYMENT_LABELS = {1: "credit_card", 2: "cash", 3: "no_charge", 4: "dispute"}
APPLY_ORDER = ["contract_change", "unit_change", "type_change", "null_spike",
               "late_arriving", "duplicate_keys", "schema_rename"]


def _shift_ts(series: pd.Series, hours: np.ndarray) -> pd.Series:
    ts = pd.to_datetime(series) - pd.to_timedelta(hours, unit="h")
    return ts.dt.strftime("%Y-%m-%d %H:%M:%S")


def apply_fault(key: str, df: pd.DataFrame, rng: np.random.Generator, params: dict) -> pd.DataFrame:
    df = df.copy()
    n = len(df)
    if key == "schema_rename":
        old, new = params.get("column", "fare_amount"), params.get("new", "fare_amt")
        if old in df.columns:
            df = df.rename(columns={old: new})
    elif key == "type_change":
        if "trip_distance" in df.columns:
            suffix = params.get("suffix", " mi")
            df["trip_distance"] = df["trip_distance"].map(lambda v: f"{float(v):.2f}{suffix}")
    elif key == "null_spike":
        mask = rng.random(n) < params.get("rate", 0.40)
        df["passenger_count"] = df["passenger_count"].astype("float").where(~mask, np.nan)
    elif key == "duplicate_keys":
        dup = df.sample(frac=params.get("rate", 0.15), random_state=int(rng.integers(1 << 30)))
        df = pd.concat([df, dup], ignore_index=True)
        df = df.sample(frac=1.0, random_state=int(rng.integers(1 << 30))).reset_index(drop=True)
    elif key == "late_arriving":
        mask = rng.random(n) < params.get("rate", 0.35)
        hours = rng.integers(26, 72, int(mask.sum()))
        df.loc[mask, "pickup_ts"] = _shift_ts(df.loc[mask, "pickup_ts"], hours).values
        df.loc[mask, "dropoff_ts"] = _shift_ts(df.loc[mask, "dropoff_ts"], hours).values
    elif key == "contract_change":
        labels = params.get("labels") or PAYMENT_LABELS
        df["payment_type"] = df["payment_type"].map(labels)
    elif key == "unit_change":
        for col in ("fare_amount", "tip_amount", "total_amount"):
            if col in df.columns:
                df[col] = (pd.to_numeric(df[col]) * params.get("factor", 100)).round().astype("int64")
    return df


class FaultInjector:
    """Holds the set of currently active faults and applies them to each batch."""

    def __init__(self, seed: int = 11):
        self.rng = np.random.default_rng(seed)
        self.active: dict[str, dict] = {}
        self._rename_cursor = 0
        self._lock = threading.Lock()

    def activate(self, key: str, params: dict | None = None) -> dict:
        if key not in CATALOGUE:
            raise KeyError(key)
        with self._lock:
            if params is None:
                params = {}
                if key == "schema_rename":
                    # same column every time, so a repeated injection is an exact recurrence
                    old, new = RENAME_VARIANTS[0]
                    params = {"column": old, "new": new}
            self.active[key] = params
            return params

    def deactivate(self, key: str) -> None:
        with self._lock:
            self.active.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self.active.clear()

    def drill_armed(self, key: str) -> bool:
        return key in self.active

    def apply(self, batch: Batch) -> Batch:
        with self._lock:
            active = dict(self.active)
        df = batch.raw
        for key in APPLY_ORDER:
            if key in active:
                df = apply_fault(key, df, self.rng, active[key])
                batch.faults.append(key)
        batch.raw = df
        return batch

    def describe(self) -> list[dict]:
        with self._lock:
            active = dict(self.active)
        out = []
        for spec in CATALOGUE.values():
            d = asdict(spec)
            d["active"] = spec.key in active
            d["params"] = active.get(spec.key)
            out.append(d)
        return out


