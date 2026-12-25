"""Versioned, local SQLite persistence for resumable Phase 6 sessions."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from .models import AgentRequest, AgentResponse

SESSION_SCHEMA_VERSION = 1


class SessionAction(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    action_id: str
    kind: Literal["RUN_REQUEST", "WAIT_FOR_USER", "STOP"]
    input_fingerprint: str
    reason: str
    outcome: str
    run_id: str | None = None
    evidence_refs: list[str] = Field(default_factory=list)
    duration_seconds: float = 0


class SessionState(BaseModel):
    """Serializable session record; only JSON data and artifact references belong here."""
    model_config = ConfigDict(extra="forbid", frozen=True)
    schema_version: Literal[1] = SESSION_SCHEMA_VERSION
    session_id: str
    request_id: str
    turn_id: str
    revision: int = Field(ge=0)
    status: Literal["RUNNING", "WAITING_FOR_USER", "COMPLETED", "BLOCKED", "FAILED"]
    stop_reason: str | None = None
    original_request: dict
    turns: list[dict]
    pending_resume_input: dict | None = None
    response: dict | None = None
    counters: dict[str, int]
    budgets: dict[str, int]
    actions: list[SessionAction]
    dataset_identity: dict | None = None
    policy_sha256: str | None = None


class SessionError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class SessionStore:
    """SQLite store with transaction serialized writes and optimistic revisions."""

    def __init__(self, path: Path):
        self.path = path.resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE IF NOT EXISTS sessions (session_id TEXT PRIMARY KEY, revision INTEGER NOT NULL, state TEXT NOT NULL)")

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=10000")
        return db

    def create(self, state: SessionState) -> None:
        with self._connect() as db:
            try:
                db.execute("INSERT INTO sessions VALUES (?, ?, ?)",
                           (state.session_id, state.revision, state.model_dump_json()))
            except sqlite3.IntegrityError as exc:
                raise SessionError("SESSION_CONFLICT", "Session ID already exists.") from exc

    def load(self, session_id: str) -> SessionState:
        with self._connect() as db:
            row = db.execute("SELECT state FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
        if row is None:
            raise SessionError("UNKNOWN_SESSION", "Session does not exist.")
        try:
            return SessionState.model_validate_json(row["state"])
        except Exception as exc:
            raise SessionError("INVALID_SESSION_STATE", "Saved session state failed schema validation.") from exc

    def save(self, state: SessionState, expected_revision: int) -> SessionState:
        next_state = state.model_copy(update={"revision": expected_revision + 1})
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            cursor = db.execute("UPDATE sessions SET revision = ?, state = ? WHERE session_id = ? AND revision = ?",
                                (next_state.revision, next_state.model_dump_json(), next_state.session_id, expected_revision))
            if cursor.rowcount != 1:
                db.rollback()
                raise SessionError("STALE_REVISION", "Session changed during this operation; inspect it before retrying.")
            db.commit()
        return next_state


def request_payload(request: AgentRequest) -> dict:
    return request.payload()


def new_session(request: AgentRequest, budgets: dict[str, int]) -> SessionState:
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    turn_id = str(uuid4())
    return SessionState(
        session_id=str(uuid4()), request_id=str(uuid4()), turn_id=turn_id, revision=0,
        status="RUNNING", original_request=request_payload(request), turns=[{
            "turn_id": turn_id, "created_at": now, "request": request_payload(request),
        }], counters={"turns": 1, "controller_steps": 0, "tool_invocations": 0, "model_attempts": 0},
        budgets=budgets, actions=[],
    )


def response_dict(response: AgentResponse) -> dict:
    """Keep the session index small; complete response data remains in immutable run evidence."""
    summary = {
        "status": response.status,
        "events": [event.model_dump(mode="json") for event in response.events],
        "unresolved_fields": [item.model_dump(mode="json") for item in response.unresolved_fields],
        "clarification_request": response.clarification_request,
        "summary": response.summary,
        "errors": [error.model_dump(mode="json") for error in response.errors],
        "run_id": response.execution.run_id,
        "evidence_refs": [ref.model_dump(mode="json") for ref in response.evidence_refs],
    }
    if response.affected_shipment_ids is None:
        summary["affected_shipment_ids"] = None
    else:
        summary["affected_shipment_count"] = len(response.affected_shipment_ids)
    return summary
