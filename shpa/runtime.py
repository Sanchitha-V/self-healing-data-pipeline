"""Runtime: wires every module together and runs the continuous monitoring loop.

Loop thread   : one micro-batch per tick -> pipeline run -> telemetry -> detection
                -> canary health evaluation -> (maybe) open an incident.
Agent thread  : one LangGraph run per incident (diagnose ... learn).
The console reads `snapshot()` and the event stream; it never touches the
pipeline or the warehouse directly.
"""
from __future__ import annotations

import shutil
import threading
import time
import traceback
from collections import deque
from pathlib import Path
from typing import Callable

import pandas as pd

from .agent.deployer import CanaryController
from .agent.detector import Detector
from .agent.diagnoser import Diagnoser
from .agent.generator import RepairGenerator
from .agent.graph import GRAPH_SPEC, STEPS, build_graph
from .agent.learned import LearnedClassifier, ensemble
from .agent.llm import GeminiClient
from .agent.memory import IncidentMemory
from .agent import reporter
from .agent.validator import ShadowValidator
from .config import Settings
from .events import EventBus, NullBus
from .pipeline import contract
from .pipeline.faults import CATALOGUE, FaultInjector
from .pipeline.runner import LINEAGE, PipelineRunner, Warehouse
from .pipeline.source import WINDOW, TripFeed
from .pipeline.transforms import VersionRegistry
from .store import Store

METRIC_KEYS = ["raw_rows", "loaded_rows", "quarantined_rows", "retention", "null_passenger_count",
               "null_payment_method", "dup_frac", "late_frac", "fare_median", "stg_ms", "total_ms"]


class Runtime:
    def __init__(self, settings: Settings, *, headless: bool = False, seed: int = 7,
                 use_llm: bool | None = None, use_memory: bool = True, persist: bool = True):
        self.settings = settings
        self.headless = headless
        self.persist = persist
        self.seed = seed
        self._use_llm_override = use_llm
        self.use_memory = use_memory
        self.on_change: list[Callable[[], None]] = []
        self.llm_diagnosis = True           # benchmark can spend the LLM quota on repairs only
        self.agent_mode = "agent"          # agent | off (benchmark baselines drive repair themselves)
        self.detections: list[dict] = []   # benchmark hook: every anomalous run
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._paused = threading.Event()
        self._thread: threading.Thread | None = None
        self._agent_thread: threading.Thread | None = None
        self.llm = GeminiClient(settings.gemini_api_key, settings.gemini_model)
        self._build()

    # ------------------------------------------------------------------ wiring
    def _build(self) -> None:
        s = self.settings
        if self.persist:
            s.ensure_dirs()
        self.bus = NullBus() if self.headless else EventBus(s.logs_dir / "events.jsonl" if self.persist else None)
        self.store = Store(s.data_dir / "shpa.db" if self.persist else ":memory:")
        self.registry = VersionRegistry(self.store, s.data_dir / "transforms" if self.persist else None)
        self.warehouse = Warehouse(s.data_dir / "warehouse.duckdb" if self.persist else ":memory:")
        self.runner = PipelineRunner(self.registry, self.warehouse, s.lake_dir if self.persist else None)
        if s.source.startswith("tlc:"):
            from .pipeline.tlc import TLCReplayFeed
            p = Path(s.source[4:])
            self.feed = TLCReplayFeed(p if p.is_absolute() else Path(__file__).resolve().parent.parent / p,
                                      max_rows=max(s.batch_rows, 400), seed=self.seed)
        else:
            self.feed = TripFeed(rows=s.batch_rows, seed=self.seed)
        last = self.store.query("SELECT MAX(batch_id) AS b FROM runs")[0]["b"]
        if last:
            self.feed.next_id = int(last) + 1
        self.injector = FaultInjector(seed=self.seed + 4)
        self.detector = Detector()
        self.learned = LearnedClassifier()
        dense = (s.retrieval == "dense" and self.llm.available) or (s.retrieval == "auto" and self.use_llm)
        self.memory = IncidentMemory(self.store, embedder=self.llm.embed if dense else None)
        self.diagnoser = Diagnoser(self.llm)
        self.generator = RepairGenerator(self.llm)
        self.validator = ShadowValidator(s.confidence_threshold)
        self.canary = CanaryController(self.registry, s.canary_stages)
        self.graph = build_graph(self)

        self.metrics: deque[dict] = deque(maxlen=150)
        self.healthy_ids: deque[int] = deque(maxlen=300)
        self.last_run: dict | None = None
        self.active: dict | None = None
        self.last_incident: dict | None = None
        self.suppressed: dict[str, int] = {}
        self.approvals: dict[str, dict] = {}
        self.counters = {"batches": 0, "healthy": 0, "rows_in": 0, "rows_loaded": 0, "rows_quarantined": 0}
        self.started_at = time.time()
        self.warmed = False
        # incidents left open by a previous process cannot resume
        for inc in self.store.incidents(200):
            if inc["status"] not in ("resolved", "escalated", "rejected", "abandoned"):
                inc["status"] = "abandoned"
                self.store.save_incident(inc)

    @property
    def use_llm(self) -> bool:
        if self._use_llm_override is not None:
            return self._use_llm_override and self.llm.available
        return self.settings.llm_enabled and self.llm.available

    def _changed(self) -> None:
        for fn in self.on_change:
            try:
                fn()
            except Exception:
                pass

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="pipeline-loop", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.canary.abort()
        for appr in self.approvals.values():
            appr["decision"] = "timeout"
            appr["event"].set()
        if self._thread:
            self._thread.join(timeout=10)
        if self._agent_thread:
            self._agent_thread.join(timeout=10)

    def pause(self, paused: bool) -> None:
        (self._paused.set if paused else self._paused.clear)()
        self.bus.publish("control", "Pipeline paused" if paused else "Pipeline resumed", source="operator")
        self._changed()

    def set_speed(self, tick_seconds: float) -> None:
        self.settings.tick_seconds = max(0.5, min(10.0, float(tick_seconds)))
        self._changed()

    def reset(self, keep_memory: bool = True) -> None:
        """Operator action: wipe pipeline state (optionally keep the learned memory)."""
        self.stop()
        s = self.settings
        mem = self.store.memories() if keep_memory else []
        self.warehouse.con.close()
        if self.persist:
            for name in ("warehouse.duckdb", "warehouse.duckdb.wal"):
                (s.data_dir / name).unlink(missing_ok=True)
            for sub in ("lake", "reports", "transforms"):
                shutil.rmtree(s.data_dir / sub, ignore_errors=True)
            (s.logs_dir / "events.jsonl").unlink(missing_ok=True)
        self.store.reset()
        for m in reversed(mem):
            self.store.add_memory(m)
        self._build()
        self.start()
        self.bus.publish("control", "Environment reset" + (" (memory kept)" if keep_memory else ""), source="operator")

    def reset_code(self) -> None:
        """Redeploy the original v1 transform, keeping memory (demonstrates learning on recurrence)."""
        with self._lock:
            self.registry.reset_to_v1()
            self.suppressed.clear()
        self.bus.publish("deploy.manual", f"Operator redeployed original code as v{self.registry.stable}",
                         level="warn", source="operator")
        self._changed()

    def rollback_to(self, version: int) -> None:
        with self._lock:
            if not self.store.version(version):
                raise KeyError(version)
            self.registry.promote(version)
        self.bus.publish("deploy.manual", f"Operator rolled stable back to v{version}", level="warn", source="operator")
        self._changed()

    # ------------------------------------------------------------------ fault control
    def inject(self, key: str, params: dict | None = None) -> dict:
        params = self.injector.activate(key, params)
        spec = CATALOGUE[key]
        self.bus.publish("chaos.inject", f"Injected fault: {spec.title}" + (f" {params}" if params else ""),
                         level="warn", source="chaos", data={"fault": key, "params": params})
        self._changed()
        return params

    def clear_fault(self, key: str | None = None) -> None:
        if key:
            self.injector.deactivate(key)
        else:
            self.injector.clear()
        self.suppressed.clear()
        self.bus.publish("chaos.clear", f"Cleared fault {key}" if key else "Cleared all faults", source="chaos")
        self._changed()

    # ------------------------------------------------------------------ loop
    def _loop(self) -> None:
        try:
            self._warmup()
        except Exception:
            self.bus.publish("runtime.error", "Warm-up failed: " + traceback.format_exc()[-400:], level="error")
        while not self._stop.is_set():
            if self._paused.is_set():
                time.sleep(0.2)
                continue
            t0 = time.time()
            try:
                self.tick()
            except Exception:
                self.bus.publish("runtime.error", "Tick failed: " + traceback.format_exc()[-600:], level="error")
            delay = self.settings.tick_seconds - (time.time() - t0)
            self._stop.wait(max(0.05, delay))

    def _warmup(self) -> None:
        n = self.settings.warmup_batches
        self.bus.publish("runtime", f"Warming up detector baselines on {n} healthy batches", source="monitor")
        for _ in range(n):
            if self._stop.is_set():
                return
            self.tick(quiet=True)
        self.warmed = True
        self.bus.publish("runtime", "Baselines ready - continuous monitoring active", source="monitor")
        self._changed()

    def tick(self, quiet: bool = False) -> dict:
        with self._lock:
            batch = self.injector.apply(self.feed.next_batch())
            routing = self.canary.routing()
            sabotage = bool(routing) and self.injector.drill_armed("canary_regression")
            run = self.runner.run(batch, routing, sabotage_canary=sabotage)
            det = self.detector.observe(run)
            if det["anomalous"] and self.detector.mode == "full" and det["classification"]:
                det["classification"] = ensemble(det["classification"], self.learned.predict(run, det), run)
            run["detection"] = {k: det[k] for k in ("anomalous", "signals", "anomaly_score", "ks", "zscores")}

            if routing:
                self._handle_canary(self.canary.evaluate(run), sabotage)

            m = run["metrics"]
            healthy = run["status"] == "healthy" and not det["anomalous"]
            if healthy:
                self.detector.learn(run)
                self.healthy_ids.append(batch.batch_id)
            self.counters["batches"] += 1
            self.counters["healthy"] += int(run["status"] == "healthy")
            self.counters["rows_in"] += m.get("raw_rows", 0)
            self.counters["rows_loaded"] += m.get("loaded_rows", 0)
            self.counters["rows_quarantined"] += m.get("quarantined_rows", 0)
            row = {"batch_id": batch.batch_id, "status": run["status"], "faults": batch.faults,
                   "anomaly_score": det["anomaly_score"], "canary_pct": routing["pct"] if routing else 0,
                   **{k: m.get(k) for k in METRIC_KEYS}}
            self.metrics.append(row)
            if self.persist:
                self.store.add_run(batch.batch_id, run["status"], row)
            self.last_run = run

            if not quiet:
                lvl = {"healthy": "info", "degraded": "warn", "failed": "error"}[run["status"]]
                msg = (f"batch {batch.batch_id} {run['status']}: {m.get('raw_rows')} in, "
                       f"{m.get('loaded_rows')} loaded, {m.get('quarantined_rows')} quarantined"
                       + (f" | canary v{routing['version']} @ {routing['pct']}%" if routing else ""))
                self.bus.publish("pipeline.run", msg, level=lvl, source="pipeline",
                                 data={"batch_id": batch.batch_id, "status": run["status"]})

            if det["anomalous"] and not quiet:
                if self.headless:
                    self.detections.append({"batch_id": batch.batch_id, "faults": list(batch.faults),
                                            "ttd_ms": round((time.time() - batch.arrived_at) * 1000, 1),
                                            "classification": det["classification"], "run": run, "det": det})
                if self.agent_mode == "agent":
                    self._on_anomaly(run, det)
        self._changed()
        return run

    def _handle_canary(self, evt: dict | None, sabotaged: bool) -> None:
        if not evt or evt["event"] == "waiting":
            return
        st = evt.get("state") or {}
        v = st.get("version")
        if evt["event"] == "advanced":
            self.bus.publish("deploy.canary", f"v{v} healthy at previous stage; widening to {evt['pct']}%",
                             source="deployer", data={"version": v, "pct": evt["pct"]})
        elif evt["event"] == "rolled_back":
            self.bus.publish("deploy.rollback", f"v{v} ROLLED BACK - {evt['detail']}", level="error",
                             source="deployer", data={"version": v})
            if sabotaged:
                self.injector.deactivate("canary_regression")   # drills are one-shot
        elif evt["event"] == "promoted":
            self.bus.publish("deploy.promote", f"v{v} promoted to stable (100% of partitions)",
                             source="deployer", data={"version": v})
            bf = self.runner.backfill()
            if self.active is not None:
                self.active["backfill"] = bf
            if bf["partitions"]:
                self.bus.publish("deploy.backfill", f"Backfilled {bf['partitions']} quarantined partition(s), "
                                 f"{bf['rows']} rows replayed through v{v}", source="deployer")

    def _on_anomaly(self, run: dict, det: dict) -> None:
        cls = det["classification"] or {"fault_class": "unclassified", "confidence": 0, "title": "Anomaly"}
        if self.active is not None:
            self.active["occurrences"] = self.active.get("occurrences", 1) + 1
            return
        if self.canary.routing():
            return
        until = self.suppressed.get(cls["fault_class"])
        if until and run["batch_id"] <= until:
            return
        self._open_incident(run, det, cls)

    # ------------------------------------------------------------------ incidents
    def _open_incident(self, run: dict, det: dict, cls: dict) -> None:
        # keep numbering unique across restarts: memory may hold incidents from earlier sessions
        ids = [i["id"] for i in self.store.incidents(1000)] + [m["incident_id"] for m in self.store.memories()]
        nums = [int(x[4:]) for x in ids if x and x.startswith("INC-") and x[4:].isdigit()]
        n = max(nums, default=0) + 1
        now = time.time()
        inc = {
            "id": f"INC-{n:04d}", "title": cls["title"], "status": "open", "opened_at": now,
            "closed_at": None, "batch_id": run["batch_id"], "fault_class": cls["fault_class"],
            "classification": cls, "injected": ",".join(run["faults"]), "signals": det["signals"],
            "time_to_detect_ms": round((now - run["arrived_at"]) * 1000, 1),
            "severity": CATALOGUE[cls["fault_class"]].severity if cls["fault_class"] in CATALOGUE else "high",
            "steps": {s: {"status": "pending"} for s in STEPS}, "occurrences": 1, "patches": [],
            "retrieved": [], "mode": "gemini" if self.use_llm else "playbook",
            "run": {k: v for k, v in run.items() if not k.startswith("_") and k != "detection"},
        }
        self.active = inc
        self.store.save_incident(inc)
        self.bus.publish("incident.open", f"{inc['id']} opened: {inc['title']} (batch {run['batch_id']})",
                         level="error", source="detector", data={"incident": inc["id"], "class": cls["fault_class"]})
        state = {"inc": inc, "run": run, "detection": det}
        self._agent_thread = threading.Thread(target=self._run_agent, args=(state,), name=f"agent-{inc['id']}",
                                              daemon=True)
        self._agent_thread.start()

    def _run_agent(self, state: dict) -> None:
        inc = state["inc"]
        try:
            self.graph.invoke(state, {"recursion_limit": 40})
        except Exception:
            inc["status"] = "escalated"
            inc["error"] = traceback.format_exc()[-1200:]
            self.bus.publish("agent.error", f"{inc['id']} agent crashed; escalated to human",
                             level="error", source="agent")
            self.finish(inc)

    def step(self, inc: dict, name: str, status: str, summary: str = "", **data) -> None:
        st = inc["steps"].setdefault(name, {})
        now = time.time()
        if status == "running" and st.get("status") != "running":
            st["started_at"] = now
        if status in ("done", "failed", "blocked", "skipped"):
            st.setdefault("started_at", now)
            st["ended_at"] = now
        st.update({"status": status, "summary": summary, **data})
        if not self.headless:
            self.store.save_incident(inc)
        lvl = {"failed": "error", "blocked": "warn"}.get(status, "info")
        if status != "running" or name in ("validate", "deploy"):
            self.bus.publish(f"agent.{name}", f"{inc['id']} {name}: {summary}", level=lvl, source="agent",
                             data={"incident": inc["id"], "step": name, "status": status})
        self._changed()

    def await_decision(self, inc: dict) -> str:
        ev = threading.Event()
        self.approvals[inc["id"]] = {"event": ev, "decision": None}
        self._changed()
        ev.wait(self.settings.approval_timeout_s)
        rec = self.approvals.pop(inc["id"], {"decision": "timeout"})
        return rec["decision"] or "timeout"

    def decide(self, incident_id: str, decision: str) -> bool:
        rec = self.approvals.get(incident_id)
        if not rec:
            return False
        rec["decision"] = decision
        rec["event"].set()
        self.bus.publish("operator", f"{incident_id}: operator chose {decision}", source="operator")
        return True

    def finish(self, inc: dict) -> None:
        inc["closed_at"] = inc.get("closed_at") or time.time()
        try:
            inc["report"] = reporter.write(inc, self.settings.reports_dir if self.persist else None)
        except Exception:
            inc["report"] = ""
        self.store.save_incident(inc)
        level = "info" if inc["status"] == "resolved" else "warn"
        msg = (f"{inc['id']} resolved autonomously in {inc['mttr_s']:.1f}s" if inc["status"] == "resolved"
               else f"{inc['id']} closed as {inc['status']}")
        self.bus.publish("incident.close", msg, level=level, source="agent", data={"incident": inc["id"]})
        with self._lock:
            if inc["status"] != "resolved":
                self.suppressed[inc["fault_class"]] = (self.last_run or {}).get("batch_id", 0) + 40
            self.last_incident = inc
            if self.active is inc:
                self.active = None
        self._changed()

    # ------------------------------------------------------------------ views
    def node_states(self) -> dict:
        run = self.last_run
        out = {n["id"]: {"status": "idle", "detail": n["detail"]} for n in LINEAGE}
        if not run:
            return out
        st = run["stages"]
        out["source"] = {"status": "warn" if run["faults"] else "ok",
                         "detail": ("faults: " + ", ".join(run["faults"])) if run["faults"] else "producer healthy"}
        for key in ("ingest", "contract", "stg", "quality", "fct", "mart", "bi"):
            if key in st:
                out[key] = {"status": st[key]["status"], "detail": st[key]["detail"], "ms": round(st[key]["ms"], 1)}
        return out

    def kpis(self) -> dict:
        incs = self.store.incidents(500)
        resolved = [i for i in incs if i["status"] == "resolved"]
        mttrs = [i["mttr_s"] for i in resolved if i.get("mttr_s") is not None]
        ttds = [i["time_to_detect_ms"] for i in incs if i.get("time_to_detect_ms") is not None]
        c = self.counters
        return {
            "batches": c["batches"], "rows_in": c["rows_in"], "rows_loaded": c["rows_loaded"],
            "rows_quarantined": c["rows_quarantined"],
            "availability": round(c["healthy"] / c["batches"] * 100, 2) if c["batches"] else 100.0,
            "incidents": len(incs), "resolved": len(resolved),
            "escalated": sum(i["status"] in ("escalated", "rejected", "awaiting_approval") for i in incs),
            "autonomous": sum(i.get("resolution") == "autonomous" for i in resolved),
            "autonomy_rate": round(sum(i.get("resolution") == "autonomous" for i in resolved) / len(incs) * 100, 1)
            if incs else None,
            "mttr_s": round(sum(mttrs) / len(mttrs), 1) if mttrs else None,
            "ttd_ms": round(sum(ttds) / len(ttds), 1) if ttds else None,
            "memory": len(self.store.memories()),
            "uptime_s": round(time.time() - self.started_at),
        }

    def snapshot(self) -> dict:
        with self._lock:
            inc = self.active or self.last_incident
            run = self.last_run
            last = None
            if run:
                last = {k: v for k, v in run.items() if not k.startswith("_")}
                for p in last.get("parts", []):
                    p.pop("out", None)
            try:
                wh = self.warehouse.kpis()
            except Exception:
                wh = {}
            stable = self.registry.stable
            sim_time = None
            if run:
                sim_time = run["window"][1]
            return {
                "now": time.time(),
                "sim_time": sim_time,
                "warmed": self.warmed,
                "paused": self._paused.is_set(),
                "tick_seconds": self.settings.tick_seconds,
                "batch_minutes": WINDOW.total_seconds() / 60,
                "source": (self.feed.describe() if hasattr(self.feed, "describe")
                           else {"source": "synthetic", "file": "seeded generator (NYC TLC schema)"}),
                "retrieval": self.memory.backend,
                "learned_classifier": self.learned.available,
                "llm": {**self.llm.stats(), "enabled": self.use_llm,
                        "mode": "gemini" if self.use_llm else "playbook"},
                "pipeline": {"stable_version": stable, "nodes": self.node_states(), "lineage": LINEAGE,
                             "last_run": last},
                "metrics": list(self.metrics),
                "kpis": self.kpis(),
                "warehouse": wh,
                "incident": inc,
                "awaiting": list(self.approvals.keys()),
                "canary": self.canary.snapshot(),
                "quarantine": self.runner.quarantine_summary(),
                "faults": self.injector.describe(),
                "graph": GRAPH_SPEC,
                "threshold": self.settings.confidence_threshold,
                "canary_stages": list(self.settings.canary_stages),
            }

    def incidents(self) -> list[dict]:
        out = []
        for i in self.store.incidents(60):
            out.append({k: i.get(k) for k in ("id", "title", "status", "fault_class", "opened_at", "closed_at",
                                               "mttr_s", "time_to_detect_ms", "injected", "version", "severity", "resolution",
                                               "batch_id", "occurrences")}
                       | {"generator": (i.get("patches") or [{}])[-1].get("generator"),
                          "confidence": ((i.get("patches") or [{}])[-1].get("validation") or {}).get("confidence")})
        return out

    def incident(self, incident_id: str) -> dict | None:
        if self.active and self.active["id"] == incident_id:
            return self.active
        for i in self.store.incidents(500):
            if i["id"] == incident_id:
                return i
        return None

    def memory_view(self, q: str | None = None) -> dict:
        mems = self.store.memories()
        items = [{k: m[k] for k in ("id", "incident_id", "created_at", "fault_class", "signature", "diagnosis",
                                    "patch_summary", "diff", "outcome", "mttr_s", "generator")} for m in mems]
        hits = self.memory.search(q, k=5, min_score=0.0) if q else []
        return {"items": items,
                "query": q, "hits": [{k: v for k, v in h.items() if k not in ("base_source", "patch_source")}
                                     for h in hits]}

    def raw_preview(self, n: int = 8) -> dict:
        run = self.last_run
        if not run:
            return {"columns": [], "rows": []}
        df: pd.DataFrame = run["_batch"].raw.head(n)
        return {"batch_id": run["batch_id"], "columns": list(df.columns),
                "rows": df.astype(str).values.tolist(), "dtypes": {c: str(t) for c, t in df.dtypes.items()}}

    def contract(self) -> dict:
        return contract.contract_doc()


