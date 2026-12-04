"""Versioned staging transform (the unit the agent is allowed to patch).

stg_trips is plain Python source with one entry point, transform(raw, ctx).
Every version is stored in the version registry; deployed versions are also
written to data/transforms/ so they can be read and diffed like normal code.
"""
from __future__ import annotations

import difflib
import re
import threading
from typing import Callable

import numpy as np
import pandas as pd

from ..store import Store

V1_SOURCE = '''"""stg_trips - staging model for the upstream trip feed.

Input : raw upstream payload (one row per trip, producer schema)
Output: typed, normalised trips conforming to the staging contract
"""
import numpy as np
import pandas as pd

PAYMENT_METHODS = {1: "card", 2: "cash", 3: "no_charge", 4: "dispute"}


def transform(raw: pd.DataFrame, ctx: dict) -> pd.DataFrame:
    out = pd.DataFrame()
    out["trip_id"] = raw["trip_id"].astype(str)
    out["vendor_id"] = raw["vendor_id"].astype(int)
    out["pickup_at"] = pd.to_datetime(raw["pickup_ts"])
    out["dropoff_at"] = pd.to_datetime(raw["dropoff_ts"])
    out["passenger_count"] = raw["passenger_count"].astype("Int64")
    out["trip_distance_mi"] = raw["trip_distance"].astype(float)
    out["pickup_zone"] = raw["pickup_zone"].astype(str)
    out["dropoff_zone"] = raw["dropoff_zone"].astype(str)
    out["payment_method"] = raw["payment_type"].map(PAYMENT_METHODS)
    out["fare_usd"] = raw["fare_amount"].astype(float).round(2)
    out["tip_usd"] = raw["tip_amount"].astype(float).round(2)
    out["total_usd"] = raw["total_amount"].astype(float).round(2)
    out["duration_min"] = (out["dropoff_at"] - out["pickup_at"]).dt.total_seconds() / 60.0

    # keep only trips that belong to this batch window (1h grace for clock skew)
    start = pd.Timestamp(ctx["window_start"]) - pd.Timedelta(hours=1)
    end = pd.Timestamp(ctx["window_end"])
    out = out[(out["pickup_at"] >= start) & (out["pickup_at"] < end)]

    return out.reset_index(drop=True)
'''

TransformFn = Callable[[pd.DataFrame, dict], pd.DataFrame]


def compile_transform(source: str) -> TransformFn:
    ns: dict = {"pd": pd, "np": np, "re": re, "__name__": "stg_trips"}
    exec(compile(source, "stg_trips.py", "exec"), ns)  # noqa: S102 - only validated versions reach here
    fn = ns.get("transform")
    if not callable(fn):
        raise ValueError("source does not define transform(raw, ctx)")
    return fn


def unified_diff(a: str, b: str, a_name: str = "a/stg_trips.py", b_name: str = "b/stg_trips.py") -> str:
    return "".join(difflib.unified_diff(a.splitlines(True), b.splitlines(True), a_name, b_name, n=2))


class VersionRegistry:
    """Tracks every stg_trips version and which one is stable."""

    def __init__(self, store: Store, transforms_dir=None):
        self.store = store
        self.dir = transforms_dir
        self._cache: dict[int, TransformFn] = {}
        self._lock = threading.Lock()
        if not self.store.versions():
            self.store.add_version(1, "data-eng (initial)", None, "stable", "Initial staging model", V1_SOURCE)
        stable = [v for v in self.store.versions() if v["status"] == "stable"]
        self.stable = stable[0]["version"] if stable else 1
        self._write_file(self.stable)

    def _write_file(self, v: int) -> None:
        if self.dir is None:
            return
        rec = self.store.version(v)
        if rec:
            (self.dir / f"stg_trips_v{v}.py").write_text(rec["source"], encoding="utf-8")

    def source(self, v: int | None = None) -> str:
        rec = self.store.version(v or self.stable)
        return rec["source"] if rec else V1_SOURCE

    def fn(self, v: int) -> TransformFn:
        with self._lock:
            if v not in self._cache:
                self._cache[v] = compile_transform(self.source(v))
            return self._cache[v]

    def next_version(self) -> int:
        vs = self.store.versions()
        return (vs[0]["version"] + 1) if vs else 1

    def create(self, source: str, author: str, summary: str, incident_id: str | None = None,
               status: str = "candidate") -> int:
        v = self.next_version()
        self.store.add_version(v, author, self.stable, status, summary, source, incident_id)
        return v

    def promote(self, v: int) -> None:
        old = self.stable
        if old != v:
            self.store.set_version_status(old, "retired")
        self.store.set_version_status(v, "stable")
        self.stable = v
        self._write_file(v)

    def mark(self, v: int, status: str) -> None:
        self.store.set_version_status(v, status)

    def reset_to_v1(self) -> None:
        """Operator action: redeploy the original code (memory is kept)."""
        for rec in self.store.versions():
            if rec["status"] in ("stable", "canary"):
                self.store.set_version_status(rec["version"], "retired")
        v = self.create(V1_SOURCE, "operator (reset)", "Redeployed original v1 code", status="stable")
        self.stable = v
        self._write_file(v)

    def listing(self) -> list[dict]:
        out = []
        for rec in self.store.versions():
            parent_src = self.source(rec["parent"]) if rec["parent"] else ""
            out.append({**rec, "diff": unified_diff(parent_src, rec["source"]) if rec["parent"] else ""})
        return out


