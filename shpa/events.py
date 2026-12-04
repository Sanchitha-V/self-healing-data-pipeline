"""In-process event bus.

Stand-in for the Kafka topics in the architecture: every module publishes
structured events here; the API streams them to the console over a WebSocket
and they are appended to a JSONL log (the Filebeat-style archive).
"""
from __future__ import annotations

import itertools
import json
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable

Subscriber = Callable[[dict], None]


class EventBus:
    def __init__(self, log_path: Path | None = None, capacity: int = 800):
        self._buf: deque[dict] = deque(maxlen=capacity)
        self._subs: list[Subscriber] = []
        self._lock = threading.Lock()
        self._ids = itertools.count(1)
        self._log_path = log_path

    def subscribe(self, fn: Subscriber) -> None:
        with self._lock:
            self._subs.append(fn)

    def publish(self, topic: str, message: str, *, level: str = "info",
                source: str = "", data: dict[str, Any] | None = None) -> dict:
        evt = {
            "id": next(self._ids),
            "ts": time.time(),
            "topic": topic,
            "level": level,
            "source": source or topic.split(".")[0],
            "message": message,
            "data": data or {},
        }
        with self._lock:
            self._buf.append(evt)
            subs = list(self._subs)
        if self._log_path is not None:
            try:
                with self._log_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(evt, default=str) + "\n")
            except OSError:
                pass
        for fn in subs:
            try:
                fn(evt)
            except Exception:  # a broken subscriber must never break the pipeline
                pass
        return evt

    def recent(self, n: int = 200) -> list[dict]:
        with self._lock:
            return list(self._buf)[-n:]

    def clear(self) -> None:
        with self._lock:
            self._buf.clear()


class NullBus(EventBus):
    """Bus that drops everything; used by the headless benchmark."""

    def publish(self, topic, message, *, level="info", source="", data=None):  # type: ignore[override]
        return {"topic": topic, "message": message, "level": level, "data": data or {}}


