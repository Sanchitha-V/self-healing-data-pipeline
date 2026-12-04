"""M6 - staged (canary) deployment with automatic rollback.

A validated version is released to a growing share of hash-partitioned traffic
(1% -> 10% -> 50% -> 100% by default). After each batch the canary partition is
health-checked (no exception, full staging suite passes); a failure at any stage
rolls back immediately. Promotion at 100% makes the version stable and triggers
a backfill of quarantined partitions.
"""
from __future__ import annotations

import threading
import time

from ..pipeline import contract
from ..pipeline.transforms import VersionRegistry


class CanaryController:
    def __init__(self, registry: VersionRegistry, stages: tuple[int, ...] = (1, 10, 50, 100),
                 max_empty_batches: int = 2):
        self.registry = registry
        self.stages = stages
        self.max_empty = max_empty_batches
        self.state: dict | None = None
        self.last: dict | None = None
        self._done = threading.Event()
        self._lock = threading.Lock()

    def start(self, version: int, incident_id: str) -> None:
        with self._lock:
            self.registry.mark(version, "canary")
            self.state = {"version": version, "incident_id": incident_id, "stage_idx": 0,
                          "stages": list(self.stages), "pct": self.stages[0], "status": "running",
                          "started_at": time.time(), "history": [], "empty": 0}
            self._done.clear()

    def routing(self) -> dict | None:
        with self._lock:
            if self.state and self.state["status"] == "running":
                return {"version": self.state["version"], "pct": self.state["pct"]}
        return None

    def evaluate(self, run: dict) -> dict | None:
        """Called by the runtime after every batch that ran with canary routing."""
        with self._lock:
            st = self.state
            if not st or st["status"] != "running":
                return None
            part = next((p for p in run["_parts"] if p.role == "canary"), None)
            if part is None or part.rows_in == 0:
                st["empty"] += 1
                if st["empty"] < self.max_empty:
                    return {"event": "waiting", "pct": st["pct"]}
                ok, detail, rows = True, "no canary traffic in window; advancing", 0
            else:
                fails = contract.failures(part.expectations)
                ok = part.ok and not part.error
                rows = part.rows_in
                detail = ("healthy: suite passed on canary partition" if ok else
                          (f"{part.error['type']}: {part.error['message']}" if part.error else
                           "failed: " + ", ".join(f["name"] for f in fails)))
            st["history"].append({"stage": st["stage_idx"], "pct": st["pct"], "batch_id": run["batch_id"],
                                  "ok": ok, "rows": rows, "detail": detail, "ts": time.time()})
            st["empty"] = 0
            if not ok:
                st["status"] = "rolled_back"
                st["ended_at"] = time.time()
                self.registry.mark(st["version"], "rolled_back")
                self.last, self.state = st, None
                self._done.set()
                return {"event": "rolled_back", "detail": detail, "state": st}
            if st["stage_idx"] + 1 >= len(st["stages"]):
                st["status"] = "promoted"
                st["ended_at"] = time.time()
                self.registry.promote(st["version"])
                self.last, self.state = st, None
                self._done.set()
                return {"event": "promoted", "state": st}
            st["stage_idx"] += 1
            st["pct"] = st["stages"][st["stage_idx"]]
            return {"event": "advanced", "pct": st["pct"], "state": st}

    def wait(self, timeout: float) -> dict | None:
        self._done.wait(timeout)
        return self.last

    def abort(self) -> None:
        with self._lock:
            if self.state:
                self.registry.mark(self.state["version"], "aborted")
                self.state["status"] = "aborted"
                self.last, self.state = self.state, None
                self._done.set()

    def snapshot(self) -> dict | None:
        with self._lock:
            st = self.state or self.last
            return dict(st) if st else None


