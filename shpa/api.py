"""HTTP + WebSocket API for the operator console."""
from __future__ import annotations

import asyncio
import json
import math
import threading
from contextlib import asynccontextmanager

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from . import bench
from .config import ROOT, settings
from .runtime import Runtime

DIST = ROOT / "frontend" / "dist"


def clean(o):
    """Make runtime structures JSON-safe (numpy scalars, NaN, timestamps)."""
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items() if not str(k).startswith("_")}
    if isinstance(o, (list, tuple, set)):
        return [clean(v) for v in o]
    if isinstance(o, np.generic):
        o = o.item()
    if isinstance(o, float):
        return None if (math.isnan(o) or math.isinf(o)) else o
    if isinstance(o, (pd.Timestamp,)):
        return o.isoformat()
    if isinstance(o, (str, int, bool)) or o is None:
        return o
    if isinstance(o, pd.DataFrame):
        return o.astype(str).to_dict("records")
    return str(o)


def dumps(o) -> str:
    return json.dumps(clean(o), separators=(",", ":"))


class Hub:
    """Fan-out of events and coalesced state updates to every connected console."""

    def __init__(self):
        self.clients: set[WebSocket] = set()
        self.loop: asyncio.AbstractEventLoop | None = None
        self.queue: asyncio.Queue | None = None
        self.dirty = threading.Event()

    def on_event(self, evt: dict) -> None:
        if self.loop and self.queue is not None:
            self.loop.call_soon_threadsafe(self.queue.put_nowait, {"type": "event", "event": evt})

    def on_change(self) -> None:
        self.dirty.set()

    async def send_all(self, text: str) -> None:
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send_text(text)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    async def pump(self) -> None:
        while True:
            try:
                msg = await asyncio.wait_for(self.queue.get(), timeout=0.35)
                if self.clients:
                    await self.send_all(dumps(msg))
            except asyncio.TimeoutError:
                pass
            if self.dirty.is_set() and self.clients:
                self.dirty.clear()
                snap = await asyncio.to_thread(runtime.snapshot)
                await self.send_all(dumps({"type": "state", "state": snap}))


hub = Hub()
runtime: Runtime = None  # type: ignore[assignment]


def _wire(rt: Runtime) -> None:
    rt.bus.subscribe(hub.on_event)
    rt.on_change.append(hub.on_change)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global runtime
    hub.loop = asyncio.get_running_loop()
    hub.queue = asyncio.Queue()
    runtime = Runtime(settings)
    _wire(runtime)
    runtime.start()
    task = asyncio.create_task(hub.pump())
    yield
    task.cancel()
    runtime.stop()


app = FastAPI(title="Self-Healing Pipeline Agent", lifespan=lifespan)


def j(o) -> Response:
    return Response(dumps(o), media_type="application/json")


# ---------------------------------------------------------------- read
@app.get("/api/state")
def state():
    return j(runtime.snapshot())


@app.get("/api/events")
def events(n: int = 300):
    return j(runtime.bus.recent(n))


@app.get("/api/incidents")
def incidents():
    return j(runtime.incidents())


@app.get("/api/incidents/{incident_id}")
def incident(incident_id: str):
    inc = runtime.incident(incident_id)
    if not inc:
        raise HTTPException(404)
    return j(inc)


@app.get("/api/reports/{incident_id}", response_class=PlainTextResponse)
def report(incident_id: str):
    inc = runtime.incident(incident_id)
    if not inc:
        raise HTTPException(404)
    return inc.get("report") or ""


@app.get("/api/versions")
def versions():
    return j({"stable": runtime.registry.stable, "versions": runtime.registry.listing()})


@app.get("/api/memory")
def memory(q: str | None = None):
    return j(runtime.memory_view(q))


@app.get("/api/contract")
def contract_doc():
    return j(runtime.contract())


@app.get("/api/raw")
def raw():
    return j(runtime.raw_preview())


@app.get("/api/bench")
def bench_status():
    return j(bench.status())


@app.get("/api/bench/extra")
def bench_extra():
    """Learned-classifier evaluation and the (quota-limited) Gemini benchmark, when they exist."""
    out = {}
    for key, f in (("classifier", settings.data_dir / "bench" / "classifier.json"),
                   ("classifier", ROOT / "shpa" / "models" / "classifier_eval.json"),
                   ("gemini", settings.data_dir / "bench" / "results_gemini.json")):
        if key not in out and f.exists():
            data = json.loads(f.read_text(encoding="utf-8"))
            out[key] = {k: v for k, v in data.items() if k != "rows"} | ({"rows": data["rows"]} if "rows" in data else {})
    return j(out)


# ---------------------------------------------------------------- write
@app.post("/api/faults/{key}")
def inject(key: str, column: str | None = None, new: str | None = None):
    params = {"column": column, "new": new} if (key == "schema_rename" and column and new) else None
    try:
        return j({"ok": True, "params": runtime.inject(key, params)})
    except KeyError:
        raise HTTPException(404, f"unknown fault {key}")


@app.delete("/api/faults/{key}")
def clear(key: str):
    runtime.clear_fault(None if key == "all" else key)
    return j({"ok": True})


@app.post("/api/incidents/{incident_id}/{decision}")
def decide(incident_id: str, decision: str):
    if decision not in ("approve", "reject"):
        raise HTTPException(400)
    if not runtime.decide(incident_id, decision):
        raise HTTPException(409, "incident is not awaiting a decision")
    return j({"ok": True})


@app.post("/api/control/{action}")
def control(action: str, value: float | None = None, keep_memory: bool = True):
    global runtime
    if action == "pause":
        runtime.pause(True)
    elif action == "resume":
        runtime.pause(False)
    elif action == "speed" and value:
        runtime.set_speed(value)
    elif action == "reset-code":
        runtime.reset_code()
    elif action == "reset":
        runtime.reset(keep_memory=keep_memory)
        _wire(runtime)  # bus was rebuilt
    else:
        raise HTTPException(400, f"unknown action {action}")
    return j({"ok": True})


@app.post("/api/versions/{version}/rollback")
def rollback(version: int):
    try:
        runtime.rollback_to(version)
    except KeyError:
        raise HTTPException(404)
    return j({"ok": True})


@app.post("/api/bench/run")
def bench_run(trials: int = 3, generator: str = "auto"):
    if not bench.start(trials=trials, generator=generator):
        raise HTTPException(409, "benchmark already running")
    return j({"ok": True})


# ---------------------------------------------------------------- live stream
@app.websocket("/ws")
async def ws(websocket: WebSocket):
    await websocket.accept()
    hub.clients.add(websocket)
    try:
        snap = await asyncio.to_thread(runtime.snapshot)
        await websocket.send_text(dumps({"type": "hello", "state": snap, "events": runtime.bus.recent(250)}))
        while True:
            await websocket.receive_text()   # keep-alive pings from the client
    except WebSocketDisconnect:
        pass
    finally:
        hub.clients.discard(websocket)


# ---------------------------------------------------------------- console (built frontend)
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        f = DIST / path
        if path and f.is_file():
            return FileResponse(f)
        return FileResponse(DIST / "index.html")
else:
    @app.get("/")
    def no_ui():
        return JSONResponse({"message": "Console not built. Run `npm run build` in frontend/ "
                                        "or `npm run dev` for the dev server on :5173."})


