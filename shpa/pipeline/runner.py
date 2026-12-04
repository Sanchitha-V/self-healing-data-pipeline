"""Pipeline runner: executes one micro-batch through the DAG.

    upstream feed -> ingest (raw archive) -> upstream contract check
                  -> stg_trips (stable / canary routed) -> staging contract
                  -> fct_trips (DuckDB upsert) -> mart_zone_hourly

Partitions that fail the staging contract are quarantined instead of loaded,
so a bad batch never reaches downstream consumers; quarantined partitions are
replayed (backfilled) once a fix is promoted.
"""
from __future__ import annotations

import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from . import contract
from .source import Batch
from .transforms import VersionRegistry

LINEAGE = [
    {"id": "source", "label": "trips_feed", "kind": "source", "detail": "Upstream producer API"},
    {"id": "ingest", "label": "ingest", "kind": "task", "detail": "Raw landing + archive"},
    {"id": "contract", "label": "upstream_contract", "kind": "check", "detail": "Producer schema contract"},
    {"id": "stg", "label": "stg_trips", "kind": "model", "detail": "Staging transform (versioned)"},
    {"id": "quality", "label": "staging_suite", "kind": "check", "detail": "11 expectations"},
    {"id": "fct", "label": "fct_trips", "kind": "table", "detail": "Warehouse fact (DuckDB)"},
    {"id": "mart", "label": "mart_zone_hourly", "kind": "table", "detail": "Revenue by zone/hour"},
    {"id": "bi", "label": "ops_dashboard", "kind": "consumer", "detail": "BI / finance consumers"},
]
DOWNSTREAM = {"source": ["ingest", "contract", "stg", "quality", "fct", "mart", "bi"],
              "stg": ["quality", "fct", "mart", "bi"]}

FCT_COLUMNS = contract.STAGING_COLUMNS


@dataclass
class PartResult:
    role: str            # stable | canary
    version: int
    rows_in: int
    ok: bool = False
    out: pd.DataFrame | None = None
    raw: pd.DataFrame | None = None
    expectations: list[dict] = field(default_factory=list)
    error: dict | None = None
    ms: float = 0.0

    def summary(self) -> dict:
        return {"role": self.role, "version": self.version, "rows_in": self.rows_in,
                "rows_out": 0 if self.out is None else len(self.out), "ok": self.ok,
                "error": self.error, "ms": round(self.ms, 1),
                "failed_expectations": contract.failures(self.expectations)}


def partition_of(raw: pd.DataFrame) -> np.ndarray:
    key = raw["trip_id"].astype(str) if "trip_id" in raw.columns else pd.Series(raw.index.astype(str))
    return (pd.util.hash_pandas_object(key, index=False).to_numpy() % 100).astype(int)


def describe_exception(exc: BaseException) -> dict:
    tb = traceback.format_exception(type(exc), exc, exc.__traceback__)
    frames = [ln for ln in "".join(tb).splitlines() if ln.strip()]
    return {"type": type(exc).__name__, "message": str(exc)[:400], "traceback": frames[-8:]}


def raw_profile(raw: pd.DataFrame, batch: Batch) -> dict:
    n = len(raw)
    m: dict = {"raw_rows": n}
    if "trip_id" in raw.columns:
        distinct = raw["trip_id"].nunique()
        m["raw_distinct"] = int(distinct)
        m["dup_frac"] = round(1 - distinct / n, 4) if n else 0.0
    if "pickup_ts" in raw.columns:
        ts = pd.to_datetime(raw["pickup_ts"], errors="coerce")
        m["late_frac"] = round(float((ts < batch.window_start - pd.Timedelta(hours=1)).mean()), 4)
    if "passenger_count" in raw.columns:
        m["raw_null_passenger"] = round(float(raw["passenger_count"].isna().mean()), 4)
    for col in ("fare_amount", "trip_distance"):
        if col in raw.columns:
            num = pd.to_numeric(raw[col], errors="coerce")
            m[f"raw_{col}_median"] = round(float(num.median()), 3) if num.notna().any() else None
            m[f"raw_{col}_numeric_frac"] = round(float(num.notna().mean()), 4)
    return m


class Warehouse:
    def __init__(self, path: str | Path = ":memory:"):
        self.con = duckdb.connect(str(path))
        self.con.execute("""
            CREATE TABLE IF NOT EXISTS fct_trips (
                trip_id VARCHAR PRIMARY KEY, vendor_id INTEGER, pickup_at TIMESTAMP,
                dropoff_at TIMESTAMP, passenger_count INTEGER, trip_distance_mi DOUBLE,
                pickup_zone VARCHAR, dropoff_zone VARCHAR, payment_method VARCHAR,
                fare_usd DOUBLE, tip_usd DOUBLE, total_usd DOUBLE, duration_min DOUBLE,
                batch_id INTEGER, version INTEGER)
        """)

    def upsert(self, df: pd.DataFrame, batch_id: int, version: int) -> int:
        if df is None or df.empty:
            return 0
        frame = df[FCT_COLUMNS].copy()
        frame["batch_id"] = batch_id
        frame["version"] = version
        frame["passenger_count"] = pd.to_numeric(frame["passenger_count"], errors="coerce")
        self.con.register("_incoming", frame)
        self.con.execute("INSERT OR REPLACE INTO fct_trips SELECT * FROM _incoming")
        self.con.unregister("_incoming")
        return len(frame)

    def refresh_mart(self) -> None:
        self.con.execute("""
            CREATE OR REPLACE TABLE mart_zone_hourly AS
            SELECT date_trunc('hour', pickup_at) AS hour, pickup_zone,
                   count(*) AS trips, round(sum(total_usd), 2) AS revenue,
                   round(avg(fare_usd), 2) AS avg_fare
            FROM fct_trips GROUP BY ALL
        """)

    def prune(self, min_batch: int) -> None:
        self.con.execute("DELETE FROM fct_trips WHERE batch_id < ?", [min_batch])

    def kpis(self) -> dict:
        row = self.con.execute("""
            SELECT count(*), coalesce(sum(total_usd),0), coalesce(avg(fare_usd),0),
                   coalesce(max(pickup_at), TIMESTAMP '1970-01-01')
            FROM fct_trips
        """).fetchone()
        zones = self.con.execute("""
            SELECT pickup_zone, count(*) n, round(sum(total_usd),0) rev FROM fct_trips
            GROUP BY 1 ORDER BY rev DESC LIMIT 6
        """).fetchall()
        return {"fct_rows": int(row[0]), "revenue": round(float(row[1]), 2),
                "avg_fare": round(float(row[2]), 2), "latest_pickup": str(row[3]),
                "top_zones": [{"zone": z, "trips": int(n), "revenue": float(r)} for z, n, r in zones]}


class PipelineRunner:
    def __init__(self, registry: VersionRegistry, warehouse: Warehouse, lake_dir: Path | None,
                 keep_raw: int = 240):
        self.registry = registry
        self.wh = warehouse
        self.lake = lake_dir
        self.keep_raw = keep_raw
        self.quarantine: list[dict] = []   # in-memory index of quarantined partitions
        self._recent: dict[int, dict] = {}  # hot cache of recent raw batches (shadow-test history)

    # ---- lake ---------------------------------------------------------------
    def archive(self, batch: Batch) -> None:
        self._recent[batch.batch_id] = {"raw": batch.raw, "ctx": batch.ctx}
        self._recent.pop(batch.batch_id - self.keep_raw, None)
        if self.lake is None:
            return
        path = self.lake / "raw" / f"batch_{batch.batch_id:06d}.pkl"
        pd.to_pickle({"raw": batch.raw, "ctx": batch.ctx, "faults": batch.faults}, path)
        old = self.lake / "raw" / f"batch_{batch.batch_id - self.keep_raw:06d}.pkl"
        if old.exists():
            old.unlink()

    def history(self, k: int, before: int, healthy_ids: list[int]) -> list[dict]:
        """Recent healthy raw batches for shadow testing.

        Prefers batches from before the incident; if a slow repair (e.g. LLM latency) has pushed those out of
        the cache, it falls back to the most recent healthy batches that are still available."""
        out = []
        ids = sorted((b for b in healthy_ids if b < before), reverse=True)
        ids += sorted((b for b in healthy_ids if b > before), reverse=True)
        for bid in ids:
            if bid in self._recent:
                out.append(self._recent[bid])
                if len(out) >= k:
                    break
                continue
            path = self.lake / "raw" / f"batch_{bid:06d}.pkl" if self.lake is not None else None
            if path is not None and path.exists():
                out.append(pd.read_pickle(path))
            if len(out) >= k:
                break
        return out

    # ---- execution ------------------------------------------------------------
    def _run_part(self, role: str, version: int, raw: pd.DataFrame, ctx: dict,
                  sabotage: bool = False) -> PartResult:
        pr = PartResult(role, version, len(raw), raw=raw)
        t0 = time.perf_counter()
        try:
            out = self.registry.fn(version)(raw.copy(), dict(ctx))
            if sabotage:
                # canary-regression drill: degrade the canary partition (drops rows, slows down)
                time.sleep(0.05)
                out = out.iloc[: int(len(out) * 0.9)]
            pr.out = out
            pr.expectations = contract.evaluate(out, raw)
            pr.ok = contract.passed(pr.expectations)
        except Exception as exc:  # the transform is user/agent code: never let it kill the runner
            pr.error = describe_exception(exc)
            pr.ok = False
        pr.ms = (time.perf_counter() - t0) * 1000
        return pr

    def run(self, batch: Batch, canary: dict | None = None, sabotage_canary: bool = False) -> dict:
        t_start = time.perf_counter()
        stages: dict[str, dict] = {}

        t = time.perf_counter()
        self.archive(batch)
        stages["ingest"] = {"status": "ok", "ms": (time.perf_counter() - t) * 1000,
                            "detail": f"{len(batch.raw)} records landed"}

        t = time.perf_counter()
        diff = contract.schema_diff(batch.raw)
        profile = raw_profile(batch.raw, batch)
        stages["contract"] = {"status": "warn" if diff["drifted"] else "ok",
                              "ms": (time.perf_counter() - t) * 1000,
                              "detail": "schema drift vs upstream contract" if diff["drifted"] else "schema matches contract"}

        # route partitions: canary gets hash-partitions [0, pct)
        stable_v = self.registry.stable
        parts: list[PartResult] = []
        if canary and canary.get("version"):
            pct = int(canary["pct"])
            mask = partition_of(batch.raw) < pct
            if mask.any():
                parts.append(self._run_part("canary", canary["version"], batch.raw[mask].reset_index(drop=True),
                                            batch.ctx, sabotage=sabotage_canary))
            if (~mask).any():
                parts.append(self._run_part("stable", stable_v, batch.raw[~mask].reset_index(drop=True), batch.ctx))
        else:
            parts.append(self._run_part("stable", stable_v, batch.raw, batch.ctx))

        stg_ms = sum(p.ms for p in parts)
        any_error = any(p.error for p in parts)
        all_ok = all(p.ok for p in parts)
        stages["stg"] = {"status": "failed" if any_error else "ok", "ms": stg_ms,
                         "detail": next((f"{p.error['type']}: {p.error['message']}" for p in parts if p.error),
                                        "transform executed")}
        exp_fail = [p for p in parts if not p.error and not p.ok]
        stages["quality"] = {"status": "skipped" if any_error and not exp_fail and len(parts) == 1 else
                             ("failed" if exp_fail else "ok"), "ms": 0.0,
                             "detail": (f"{len(contract.failures(exp_fail[0].expectations))} expectation(s) failed"
                                        if exp_fail else "suite passed")}

        # load passing partitions, quarantine the rest
        t = time.perf_counter()
        loaded = quarantined = 0
        for p in parts:
            if p.ok:
                loaded += self.wh.upsert(p.out, batch.batch_id, p.version)
            else:
                quarantined += p.rows_in
                self._quarantine(batch, p)
        self.wh.refresh_mart()
        if batch.batch_id % 50 == 0:
            self.wh.prune(batch.batch_id - 3000)
        load_ms = (time.perf_counter() - t) * 1000
        stages["fct"] = {"status": "ok" if loaded and not quarantined else ("warn" if loaded else "stale"),
                         "ms": load_ms, "detail": f"{loaded} upserted, {quarantined} quarantined"}
        stages["mart"] = {"status": stages["fct"]["status"], "ms": 0.0, "detail": "refreshed"}
        stages["bi"] = {"status": "ok" if all_ok else "stale", "ms": 0.0,
                        "detail": "fresh" if all_ok else "serving stale numbers"}

        # telemetry
        main = next((p for p in parts if p.role == "stable"), parts[0])
        metrics = dict(profile)
        out_frames = [p.out for p in parts if p.out is not None]
        out_all = pd.concat(out_frames, ignore_index=True) if out_frames else None
        if out_all is not None and len(out_all):
            denom = metrics.get("raw_distinct") or len(batch.raw)
            metrics["retention"] = round(len(out_all) / denom, 4) if denom else 1.0
            for col in ("passenger_count", "payment_method"):
                if col in out_all.columns:
                    metrics[f"null_{col}"] = round(float(out_all[col].isna().mean()), 4)
            if "fare_usd" in out_all.columns:
                metrics["fare_median"] = round(float(pd.to_numeric(out_all["fare_usd"], errors="coerce").median()), 3)
        else:
            metrics["retention"] = 0.0
        metrics.update({
            "stg_ms": round(stg_ms, 2), "load_ms": round(load_ms, 2),
            "total_ms": round((time.perf_counter() - t_start) * 1000, 2),
            "loaded_rows": loaded, "quarantined_rows": quarantined,
        })

        status = "healthy" if all_ok else ("degraded" if loaded else "failed")
        exp = main.expectations if main.expectations else []
        return {
            "batch_id": batch.batch_id,
            "window": [batch.window_start.isoformat(), batch.window_end.isoformat()],
            "arrived_at": batch.arrived_at,
            "faults": list(batch.faults),
            "status": status,
            "stages": stages,
            "schema_diff": diff,
            "metrics": metrics,
            "parts": [p.summary() for p in parts],
            "expectations": exp,
            "error": main.error,
            "canary": canary,
            "_parts": parts,           # internal, stripped before serialisation
            "_batch": batch,
        }

    # ---- quarantine & backfill -------------------------------------------------
    def _quarantine(self, batch: Batch, p: PartResult) -> None:
        rec = {"batch_id": batch.batch_id, "role": p.role, "rows": p.rows_in, "ctx": batch.ctx}
        if self.lake is not None:
            path = self.lake / "quarantine" / f"batch_{batch.batch_id:06d}_{p.role}.pkl"
            pd.to_pickle({"raw": p.raw, "ctx": batch.ctx}, path)
            rec["path"] = str(path)
        else:
            rec["raw"] = p.raw
        self.quarantine.append(rec)

    def backfill(self) -> dict:
        """Replay quarantined partitions through the (newly promoted) stable version."""
        replayed = rows = still_bad = 0
        remaining = []
        for rec in self.quarantine:
            payload = pd.read_pickle(rec["path"]) if "path" in rec else {"raw": rec["raw"], "ctx": rec["ctx"]}
            pr = self._run_part("stable", self.registry.stable, payload["raw"], payload["ctx"])
            if pr.ok:
                rows += self.wh.upsert(pr.out, rec["batch_id"], pr.version)
                replayed += 1
                if "path" in rec:
                    Path(rec["path"]).unlink(missing_ok=True)
            else:
                still_bad += 1
                remaining.append(rec)
        self.quarantine = remaining
        if replayed:
            self.wh.refresh_mart()
        return {"partitions": replayed, "rows": rows, "remaining": still_bad}

    def quarantine_summary(self) -> dict:
        return {"partitions": len(self.quarantine), "rows": int(sum(r["rows"] for r in self.quarantine))}


