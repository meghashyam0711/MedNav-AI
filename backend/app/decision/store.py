"""Persistence of important decisions and safety events (SQLite, standard library).

The project had no database before Phase 7; SQLite keeps this dependency-free.
Path: ``MEDNAV_DB_PATH`` (default ``backend/data/mednav.db``; ``:memory:`` in tests).
"""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from app.decision.schemas import DecisionRecord, SafetyEvent


# Versioned schema migrations, applied in order; PRAGMA user_version stores the current version.
# Append new entries - never edit an applied one.
MIGRATIONS: list[str] = [
    # 1: initial schema
    """
    CREATE TABLE IF NOT EXISTS decisions (
        id INTEGER PRIMARY KEY AUTOINCREMENT, run_key TEXT, time_s REAL, action TEXT,
        risk_level TEXT, risk_score REAL, priority TEXT, reason TEXT, payload TEXT);
    CREATE TABLE IF NOT EXISTS safety_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT, run_key TEXT, time_s REAL, kind TEXT,
        severity TEXT, message TEXT, payload TEXT);
    """,
    # 2: indexes for history queries
    """
    CREATE INDEX IF NOT EXISTS ix_decisions_run ON decisions(run_key, id);
    CREATE INDEX IF NOT EXISTS ix_safety_run ON safety_events(run_key, id);
    """,
]


def migrate(db: sqlite3.Connection) -> int:
    version = db.execute("PRAGMA user_version").fetchone()[0]
    for number, script in enumerate(MIGRATIONS[version:], start=version + 1):
        db.executescript(script)
        db.execute(f"PRAGMA user_version = {number}")
        db.commit()
    return len(MIGRATIONS)


class DecisionStore:
    def __init__(self, path: str) -> None:
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False)
        self.schema_version = migrate(self._db)

    def save_decision(self, run_key: str, record: DecisionRecord) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO decisions (run_key, time_s, action, risk_level, risk_score, priority, reason, payload)"
                " VALUES (?,?,?,?,?,?,?,?)",
                (run_key, record.time_s, record.selected_action.value, record.risk_level.value, record.risk.score,
                 record.priority.value, record.reason, record.model_dump_json()),
            )
            self._db.commit()

    def save_safety_event(self, run_key: str, event: SafetyEvent) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO safety_events (run_key, time_s, kind, severity, message, payload) VALUES (?,?,?,?,?,?)",
                (run_key, event.time_s, event.kind, event.severity, event.message, event.model_dump_json()),
            )
            self._db.commit()

    def recent_decisions(self, limit: int = 50) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT payload FROM decisions ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [json.loads(r[0]) for r in rows]

    def recent_safety_events(self, limit: int = 50) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT payload FROM safety_events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [json.loads(r[0]) for r in rows]

    def counts(self) -> dict[str, int]:
        with self._lock:
            d = self._db.execute("SELECT COUNT(*) FROM decisions").fetchone()[0]
            s = self._db.execute("SELECT COUNT(*) FROM safety_events").fetchone()[0]
        return {"decisions": d, "safety_events": s}
