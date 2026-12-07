from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    """Base contract forbidding undeclared fields."""

    model_config = ConfigDict(extra="forbid")


class NextAction(StrictModel):
    """Structured action proposed by the reasoning model."""

    type: Literal["tool", "response", "handoff"]
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class ModelResponse(StrictModel):
    """Section 14 output contract validated at the application boundary."""

    status: Literal["continue", "done", "needs_input", "blocked"]
    reasoning_summary: str
    facts_used: list[str] = Field(default_factory=list)
    next_action: NextAction
    uncertainties: list[str] = Field(default_factory=list)
    success_evidence: list[str] = Field(default_factory=list)


class LoopBudget(StrictModel):
    """Hard execution limits enforced outside the model."""

    max_iterations: int = Field(default=5, ge=1)
    max_duration_seconds: float = Field(default=30.0, gt=0)
    max_tokens: int = Field(default=50_000, ge=1)
    max_cost: float = Field(default=0.50, gt=0)


class HandoffMessage(StrictModel):
    """Structured specialist-to-specialist handoff (Section 7)."""

    task_id: str
    from_agent: str
    to_agent: str
    status: Literal["completed", "blocked", "needs_input"]
    facts: dict[str, Any] = Field(default_factory=dict)
    evidence: list[str] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)
    requested_next_action: str


class ReviewResult(StrictModel):
    """Section 15 independent reviewer output contract."""

    verdict: Literal["pass", "fail", "uncertain"]
    score: float = Field(ge=0.0, le=1.0)
    blocking_issues: list[str] = Field(default_factory=list)
    non_blocking_issues: list[str] = Field(default_factory=list)
    evidence_checked: list[str] = Field(default_factory=list)
    recommended_next_step: Literal["accept", "revise", "human_review"]


class SemanticMemoryItem(StrictModel):
    """Semantic understanding record with provenance and TTL (Section 9)."""

    memory_id: str
    user_id: str
    statement: str
    confidence: float = Field(ge=0.0, le=1.0)
    source_session_ids: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    last_confirmed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    expires_at: datetime | None = None
    sensitivity: Literal["low", "medium", "high"] = "low"


class TraceEvent(StrictModel):
    """Observability event emitted during agent execution (Section 12)."""

    event_type: Literal[
        "run_started",
        "context_loaded",
        "model_called",
        "tool_requested",
        "tool_validated",
        "tool_completed",
        "route_selected",
        "approval_requested",
        "approval_received",
        "memory_written",
        "evaluation_completed",
        "run_completed",
        "run_failed",
        "run_escalated",
    ]
    run_id: str
    trace_id: str
    user_id: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    latency_ms: float = 0.0
    model_version: str = "gemini-neon-4"
    prompt_version: str = "v1"
    tool_version: str = "v1"
    payload: dict[str, Any] = Field(default_factory=dict)
