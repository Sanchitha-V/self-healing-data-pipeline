"""SQLite-backed stores: run telemetry, incidents, transform versions, memory.

Stand-in for the PostgreSQL incident store. Each table is small and the access
pattern is simple, so a single connection guarded by a lock is enough.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    batch_id INTEGER PRIMARY KEY,
    ts REAL, status TEXT, metrics TEXT
);
CREATE TABLE IF NOT EXISTS incidents (
    id TEXT PRIMARY KEY,
    opened_at REAL, closed_at REAL,
    status TEXT, fault_class TEXT, injected TEXT,
    summary TEXT, body TEXT
);
CREATE TABLE IF NOT EXISTS versions (
    version INTEGER PRIMARY KEY,
    created_at REAL, author TEXT, parent INTEGER,
    status TEXT, summary TEXT, source TEXT, incident_id TEXT
);
CREATE TABLE IF NOT EXISTS memory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id TEXT, created_at REAL, fault_class TEXT,
    signature TEXT, diagnosis TEXT, patch_summary TEXT,
    base_source TEXT, patch_source TEXT, diff TEXT,
    outcome TEXT, mttr_s REAL, generator TEXT
);
"""


class Store:
    def __init__(self, path: Path | str):
        self.path = path
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock:
            self._conn.executescript(SCHEMA)
            cols = {r[1] for r in self._conn.execute("PRAGMA table_info(memory)")}
            if "embedding" not in cols:      # migration: dense-retrieval vectors (JSON list)
                self._conn.execute("ALTER TABLE memory ADD COLUMN embedding TEXT")
            self._conn.commit()

    # ---- generic helpers -------------------------------------------------
    def execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.execute(sql, params)
            self._conn.commit()
            return cur

    def query(self, sql: str, params: tuple = ()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, params).fetchall()]

    def reset(self, tables: tuple[str, ...] = ("runs", "incidents", "versions", "memory")) -> None:
        with self._lock:
            for t in tables:
                self._conn.execute(f"DELETE FROM {t}")
            self._conn.commit()

    # ---- runs -------------------------------------------------------------
    def add_run(self, batch_id: int, status: str, metrics: dict[str, Any]) -> None:
        self.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?,?)",
                     (batch_id, time.time(), status, json.dumps(metrics, default=float)))

    # ---- incidents ----------------------------------------------------------
    def save_incident(self, inc: dict) -> None:
        self.execute(
            "INSERT OR REPLACE INTO incidents VALUES (?,?,?,?,?,?,?,?)",
            (inc["id"], inc["opened_at"], inc.get("closed_at"), inc["status"],
             inc.get("fault_class"), inc.get("injected"), inc.get("title", ""),
             json.dumps(inc, default=str)),
        )

    def incidents(self, limit: int = 50) -> list[dict]:
        rows = self.query("SELECT body FROM incidents ORDER BY opened_at DESC LIMIT ?", (limit,))
        return [json.loads(r["body"]) for r in rows]

    def incident_count(self) -> int:
        return self.query("SELECT COUNT(*) AS n FROM incidents")[0]["n"]

    # ---- transform versions ---------------------------------------------------
    def add_version(self, version: int, author: str, parent: int | None, status: str,
                    summary: str, source: str, incident_id: str | None = None) -> None:
        self.execute("INSERT OR REPLACE INTO versions VALUES (?,?,?,?,?,?,?,?)",
                     (version, time.time(), author, parent, status, summary, source, incident_id))

    def set_version_status(self, version: int, status: str) -> None:
        self.execute("UPDATE versions SET status=? WHERE version=?", (status, version))

    def versions(self) -> list[dict]:
        return self.query("SELECT * FROM versions ORDER BY version DESC")

    def version(self, version: int) -> dict | None:
        rows = self.query("SELECT * FROM versions WHERE version=?", (version,))
        return rows[0] if rows else None

    # ---- memory -----------------------------------------------------------------
    def add_memory(self, rec: dict) -> int:
        cols = ("incident_id", "created_at", "fault_class", "signature", "diagnosis",
                "patch_summary", "base_source", "patch_source", "diff", "outcome",
                "mttr_s", "generator", "embedding")
        cur = self.execute(f"INSERT INTO memory ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                           tuple(rec.get(c) for c in cols))
        return int(cur.lastrowid)

    def set_memory_embedding(self, memory_id: int, embedding: str) -> None:
        self.execute("UPDATE memory SET embedding=? WHERE id=?", (embedding, memory_id))

    def memories(self) -> list[dict]:
        return self.query("SELECT * FROM memory ORDER BY id DESC")


