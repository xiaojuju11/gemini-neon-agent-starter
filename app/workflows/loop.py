from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from app.models.contracts import LoopBudget, ModelResponse
from app.models.model_client import ModelClient
from app.observability.tracer import TraceLogger
from app.tools.registry import ToolError, ToolRegistry


@dataclass(frozen=True)
class EvaluationScore:
    """External evaluator verdict returned on every loop iteration."""

    passed: bool
    reason: str
    score: float = 0.0


class LoopEvaluator(Protocol):
    """Independent evaluator verifying an objective success condition."""

    def evaluate(self, task: str, observation: dict[str, Any]) -> EvaluationScore:
        """Score the latest observation against the task acceptance criteria."""
        ...


@dataclass
class LoopState:
    """Mutable loop runtime tracking budgets, failures, and history."""

    task: str
    iterations: int = 0
    tokens_used: int = 0
    cost_usd: float = 0.0
    repeated_failure_count: int = 0
    last_error: str = ""
    records: list[dict[str, Any]] = field(default_factory=list)

    def record(
        self,
        proposal: ModelResponse,
        observation: dict[str, Any],
        score: EvaluationScore,
    ) -> None:
        """Append attempt details and track consecutive identical failures."""
        self.records.append(
            {
                "iteration": self.iterations,
                "proposal": proposal.model_dump(),
                "observation": observation,
                "passed": score.passed,
                "reason": score.reason,
            }
        )
        if observation.get("error"):
            err = str(observation["error"])
            if err == self.last_error:
                self.repeated_failure_count += 1
            else:
                self.repeated_failure_count = 1
                self.last_error = err
        else:
            self.repeated_failure_count = 0
            self.last_error = ""


@dataclass(frozen=True)
class LoopOutcome:
    """Final bounded-loop result."""

    status: Literal["success", "escalated"]
    stop_reason: str
    state: LoopState


def run_bounded_loop(
    task: str,
    model: ModelClient,
    tools: ToolRegistry,
    budget: LoopBudget,
    evaluator: LoopEvaluator,
    *,
    allowlist: set[str],
    confirmed_side_effects: bool = False,
    tracer: TraceLogger | None = None,
) -> LoopOutcome:
    """Execute Section 6 bounded Plan -> Act -> Observe -> Check -> Improve loop."""
    state = LoopState(task=task)
    started = time.monotonic()

    for attempt in range(1, budget.max_iterations + 1):
        elapsed = time.monotonic() - started
        if elapsed >= budget.max_duration_seconds:
            if tracer:
                tracer.emit("run_escalated", {"reason": "max_duration_exceeded"})
            return LoopOutcome("escalated", "max_duration_exceeded", state)

        state.iterations = attempt
        turn = model.act({"task": task, "attempt": attempt, "history": state.records})
        state.tokens_used += turn.tokens_used
        state.cost_usd += turn.cost_usd
        if tracer:
            tracer.emit(
                "model_called",
                {"attempt": attempt, "tokens": turn.tokens_used, "cost_usd": turn.cost_usd},
            )

        proposal = turn.response
        observation = _execute_proposal(
            proposal=proposal,
            tools=tools,
            allowlist=allowlist,
            confirmed=confirmed_side_effects,
            tracer=tracer,
        )
        score = evaluator.evaluate(task, observation)
        state.record(proposal, observation, score)

        if score.passed:
            if tracer:
                tracer.emit("evaluation_completed", {"passed": True, "score": score.score})
                tracer.emit("run_completed", {"iterations": attempt})
            return LoopOutcome("success", "criteria_passed", state)

        if state.cost_usd >= budget.max_cost:
            if tracer:
                tracer.emit("run_escalated", {"reason": "max_cost_exceeded"})
            return LoopOutcome("escalated", "max_cost_exceeded", state)

        if state.tokens_used >= budget.max_tokens:
            if tracer:
                tracer.emit("run_escalated", {"reason": "max_tokens_exceeded"})
            return LoopOutcome("escalated", "max_tokens_exceeded", state)

        if state.repeated_failure_count >= 2:
            if tracer:
                tracer.emit("run_escalated", {"reason": "repeated_failure_stop"})
            return LoopOutcome("escalated", "repeated_failure_stop", state)

    if tracer:
        tracer.emit("run_escalated", {"reason": "max_iterations_exhausted"})
    return LoopOutcome("escalated", "max_iterations_exhausted", state)


def _execute_proposal(
    *,
    proposal: ModelResponse,
    tools: ToolRegistry,
    allowlist: set[str],
    confirmed: bool,
    tracer: TraceLogger | None,
) -> dict[str, Any]:
    action = proposal.next_action
    if action.type == "response":
        return {"response": action.arguments, "evidence": proposal.success_evidence}
    if action.type == "tool":
        try:
            return tools.execute(
                action.name,
                action.arguments,
                allowlist=allowlist,
                confirmed=confirmed,
                tracer=tracer,
            )
        except ToolError as exc:
            return {"error": f"{exc.code}: {exc.message}"}
    return {"error": f"UNSUPPORTED_ACTION_TYPE: {action.type}"}
