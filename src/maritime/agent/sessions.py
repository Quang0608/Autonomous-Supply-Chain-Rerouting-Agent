"""Small ownership and budget registry; graph state lives in LangGraph checkpoints."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict


def now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class SessionError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class SessionState(BaseModel):
    """Read view assembled from the ownership registry and native graph checkpoint."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    session_id: str
    revision: int
    status: Literal["RUNNING", "WAITING_FOR_USER", "COMPLETED", "BLOCKED", "FAILED", "UNCERTAIN"]
    stop_reason: str | None = None
    counters: dict[str, int]
    budgets: dict[str, int]
    config_identity: dict
    checkpoint: dict | None = None
    pending_clarification: dict | None = None


class SessionRegistry:
    """Atomic execution ownership, cumulative reservations, and lifecycle metadata only."""

    def __init__(self, path: Path):
        self.path = path.resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE IF NOT EXISTS sessions (session_id TEXT PRIMARY KEY, revision INTEGER NOT NULL, status TEXT NOT NULL, owner TEXT, updated_at TEXT NOT NULL, budgets TEXT NOT NULL, counters TEXT NOT NULL, config_identity TEXT NOT NULL, stop_reason TEXT, last_fingerprint TEXT)")
            columns = {row[1] for row in db.execute("PRAGMA table_info(sessions)")}
            if "no_progress_count" not in columns:
                db.execute("ALTER TABLE sessions ADD COLUMN no_progress_count INTEGER NOT NULL DEFAULT 0")

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=15000")
        return db

    def create(self, session_id: str, owner: str, budgets: dict[str, int], config_identity: dict,
               counters: dict[str, int], fingerprint: str) -> None:
        with self._connect() as db:
            try:
                db.execute("INSERT INTO sessions (session_id,revision,status,owner,updated_at,budgets,counters,config_identity,stop_reason,last_fingerprint,no_progress_count) VALUES (?, 0, 'RUNNING', ?, ?, ?, ?, ?, NULL, ?, 0)",
                           (session_id, owner, now(), json.dumps(budgets), json.dumps(counters),
                            json.dumps(config_identity, sort_keys=True), fingerprint))
            except sqlite3.IntegrityError as exc:
                raise SessionError("SESSION_CONFLICT", "Session ID already exists.") from exc

    def load(self, session_id: str) -> dict:
        with self._connect() as db:
            row = db.execute("SELECT * FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
        if row is None:
            raise SessionError("UNKNOWN_SESSION", "Session does not exist.")
        return {**dict(row), "budgets": json.loads(row["budgets"]), "counters": json.loads(row["counters"]),
                "config_identity": json.loads(row["config_identity"])}

    def claim(self, session_id: str, expected_revision: int, owner: str, fingerprint: str,
              reserve: dict[str, int], max_turns: int) -> dict:
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
            if row is None:
                db.rollback()
                raise SessionError("UNKNOWN_SESSION", "Session does not exist.")
            counters, budgets = json.loads(row["counters"]), json.loads(row["budgets"])
            if row["revision"] != expected_revision:
                db.rollback()
                raise SessionError("STALE_REVISION", "Session revision changed; inspect before retrying.")
            if row["owner"] is not None or row["status"] == "RUNNING":
                db.rollback()
                raise SessionError("SESSION_BUSY", "Another execution owns this session or a prior execution is uncertain.")
            if row["status"] != "WAITING_FOR_USER":
                db.rollback()
                raise SessionError("SESSION_NOT_WAITING", "Only a waiting session can be resumed.")
            if row["last_fingerprint"] == fingerprint:
                no_progress = row["no_progress_count"] + 1
                stop = no_progress >= budgets.get("no_progress", 2)
                db.execute("UPDATE sessions SET revision = revision + 1, status = ?, owner = NULL, updated_at = ?, no_progress_count = ?, stop_reason = ? WHERE session_id = ?",
                           ("BLOCKED" if stop else "WAITING_FOR_USER", now(), no_progress,
                            "NO_PROGRESS_LIMIT" if stop else None, session_id))
                db.commit()
                if stop:
                    raise SessionError("NO_PROGRESS_LIMIT", "Clarification stopped after repeated unchanged replies.")
                raise SessionError("NO_PROGRESS", "This reply was already supplied; answer a pending question with new information.")
            if counters["turns"] + 1 > min(max_turns, budgets["turns"]):
                db.rollback()
                raise SessionError("TURN_BUDGET_EXHAUSTED", "Session turn budget exhausted.")
            for key, amount in reserve.items():
                if counters[key] + amount > budgets[key]:
                    db.rollback()
                    raise SessionError(f"{key.upper()}_BUDGET_EXHAUSTED", f"Session {key} budget exhausted.")
            for key, amount in reserve.items():
                counters[key] += amount
            counters["turns"] += 1
            db.execute("UPDATE sessions SET revision = revision + 1, status = 'RUNNING', owner = ?, updated_at = ?, counters = ?, last_fingerprint = ?, stop_reason = NULL WHERE session_id = ?",
                       (owner, now(), json.dumps(counters), fingerprint, session_id))
            db.commit()
        return self.load(session_id)

    def reserve(self, session_id: str, owner: str, key: str, amount: int = 1) -> None:
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT counters, budgets, owner FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
            if row is None or row["owner"] != owner:
                db.rollback()
                raise SessionError("OWNERSHIP_LOST", "Execution ownership was lost.")
            counters, budgets = json.loads(row["counters"]), json.loads(row["budgets"])
            if counters[key] + amount > budgets[key]:
                db.rollback()
                raise SessionError(f"{key.upper()}_BUDGET_EXHAUSTED", f"Session {key} budget exhausted.")
            counters[key] += amount
            db.execute("UPDATE sessions SET counters = ?, updated_at = ? WHERE session_id = ? AND owner = ?",
                       (json.dumps(counters), now(), session_id, owner))
            db.commit()

    def record_progress(self, session_id: str, owner: str, progressed: bool, limit: int) -> int:
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT no_progress_count, owner FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
            if row is None or row["owner"] != owner:
                db.rollback()
                raise SessionError("OWNERSHIP_LOST", "Execution ownership was lost while accounting for progress.")
            count = 0 if progressed else row["no_progress_count"] + 1
            db.execute("UPDATE sessions SET no_progress_count = ?, updated_at = ? WHERE session_id = ? AND owner = ?",
                       (count, now(), session_id, owner))
            db.commit()
        return count

    def stop_waiting(self, session_id: str, revision: int, reason: str) -> None:
        with self._connect() as db:
            cursor = db.execute("UPDATE sessions SET revision = revision + 1, status = 'BLOCKED', stop_reason = ?, updated_at = ? WHERE session_id = ? AND revision = ? AND status = 'WAITING_FOR_USER' AND owner IS NULL",
                                (reason, now(), session_id, revision))
            if cursor.rowcount != 1:
                raise SessionError("STALE_REVISION", "Session changed before it could be safely stopped.")

    def mark_uncertain(self, session_id: str, revision: int) -> None:
        with self._connect() as db:
            cursor = db.execute("UPDATE sessions SET revision = revision + 1, status = 'UNCERTAIN', owner = NULL, stop_reason = 'OPERATOR_MARKED_UNCERTAIN', updated_at = ? WHERE session_id = ? AND revision = ? AND status = 'RUNNING'",
                                (now(), session_id, revision))
            if cursor.rowcount != 1:
                raise SessionError("SESSION_NOT_ABANDONED", "Only an abandoned running session at the expected revision can be marked uncertain.")

    def finish(self, session_id: str, owner: str, status: str, stop_reason: str | None = None) -> None:
        with self._connect() as db:
            cursor = db.execute("UPDATE sessions SET revision = revision + 1, status = ?, owner = NULL, updated_at = ?, stop_reason = ? WHERE session_id = ? AND owner = ?",
                                (status, now(), stop_reason, session_id, owner))
            if cursor.rowcount != 1:
                raise SessionError("OWNERSHIP_LOST", "Could not commit session status because execution ownership was lost.")

    def state_view(self, session_id: str, checkpoint: dict | None = None, pending: dict | None = None) -> SessionState:
        record = self.load(session_id)
        counters = {**record["counters"], "consecutive_no_progress": record["no_progress_count"]}
        return SessionState(session_id=session_id, revision=record["revision"], status=record["status"],
                            stop_reason=record["stop_reason"], counters=counters,
                            budgets=record["budgets"], config_identity=record["config_identity"],
                            checkpoint=checkpoint, pending_clarification=pending)
