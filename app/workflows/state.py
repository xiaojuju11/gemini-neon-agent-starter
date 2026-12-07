from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from app.models.contracts import StrictModel


class WorkflowState(StrictModel):
    """Typed persistent state for pause/resume graph workflows (Section 5)."""

    workflow_id: str
    order_id: str
    user_id: str
    status: Literal[
        "running",
        "WAITING_FOR_APPROVAL",
        "completed",
        "rejected",
        "needs_input",
        "escalated",
        "failed",
    ] = "running"
    route: str = ""
    facts: dict[str, Any] = Field(default_factory=dict)
    eligibility: dict[str, Any] = Field(default_factory=dict)
    preview: dict[str, Any] = Field(default_factory=dict)
    proposed_refund_amount: float = 0.0
    idempotency_key: str = ""
    result: dict[str, Any] = Field(default_factory=dict)
    approval_decision: dict[str, Any] | None = None
    error: str = ""


class WorkflowStateStore:
    """SQLite-backed workflow persistence allowing true pause and resume."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS workflows (
                workflow_id TEXT PRIMARY KEY,
                state_json TEXT NOT NULL
            )
            """
        )
        self._conn.commit()

    def save(self, state: WorkflowState) -> None:
        """Persist typed workflow state."""
        self._conn.execute(
            """
            INSERT INTO workflows (workflow_id, state_json)
            VALUES (?, ?)
            ON CONFLICT(workflow_id) DO UPDATE SET state_json = excluded.state_json
            """,
            (state.workflow_id, state.model_dump_json()),
        )
        self._conn.commit()

    def load(self, workflow_id: str) -> WorkflowState | None:
        """Load persisted workflow state by ID."""
        row = self._conn.execute(
            "SELECT state_json FROM workflows WHERE workflow_id = ?",
            (workflow_id,),
        ).fetchone()
        if not row:
            return None
        return WorkflowState.model_validate(json.loads(row[0]))

    def close(self) -> None:
        """Close the SQLite connection."""
        self._conn.close()
