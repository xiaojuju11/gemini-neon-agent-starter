from __future__ import annotations

from typing import Any

from app.models.contracts import LoopBudget, ModelResponse, NextAction
from app.models.model_client import DeterministicMockClient, ModelTurnResult
from app.tools.read.order_read import SandboxOrderStore, register_order_read_tools
from app.tools.registry import ToolRegistry
from app.workflows.loop import EvaluationScore, run_bounded_loop


def _read_registry() -> ToolRegistry:
    registry = ToolRegistry()
    register_order_read_tools(registry, SandboxOrderStore.with_sample_data())
    return registry


def test_loop_stops_on_external_evaluator_success() -> None:
    class OrderFoundEvaluator:
        def evaluate(self, task: str, observation: dict[str, Any]) -> EvaluationScore:
            passed = observation.get("order_id") == "ORD-100"
            return EvaluationScore(passed=passed, reason="ok" if passed else "missing", score=1.0)

    model = DeterministicMockClient(
        handler=lambda _s: ModelTurnResult(
            response=ModelResponse(
                status="continue",
                reasoning_summary="fetch order",
                next_action=NextAction(
                    type="tool", name="get_order", arguments={"order_id": "ORD-100"}
                ),
            ),
            tokens_used=50,
            cost_usd=0.01,
        )
    )
    outcome = run_bounded_loop(
        task="lookup ORD-100",
        model=model,
        tools=_read_registry(),
        budget=LoopBudget(max_iterations=3),
        evaluator=OrderFoundEvaluator(),
        allowlist={"get_order"},
    )
    assert outcome.status == "success"
    assert outcome.state.iterations == 1


def test_loop_stops_on_cost_budget_and_repeated_failures() -> None:
    class NeverPass:
        def evaluate(self, task: str, observation: dict[str, Any]) -> EvaluationScore:
            return EvaluationScore(passed=False, reason="nope")

    expensive_model = DeterministicMockClient(
        handler=lambda _s: ModelTurnResult(
            response=ModelResponse(
                status="continue",
                reasoning_summary="try",
                next_action=NextAction(
                    type="tool", name="get_order", arguments={"order_id": "ORD-100"}
                ),
            ),
            tokens_used=100,
            cost_usd=0.25,
        )
    )
    cost_outcome = run_bounded_loop(
        task="test cost",
        model=expensive_model,
        tools=_read_registry(),
        budget=LoopBudget(max_iterations=10, max_cost=0.25),
        evaluator=NeverPass(),
        allowlist={"get_order"},
    )
    assert cost_outcome.status == "escalated"
    assert cost_outcome.stop_reason == "max_cost_exceeded"

    failing_model = DeterministicMockClient(
        handler=lambda _s: ModelTurnResult(
            response=ModelResponse(
                status="continue",
                reasoning_summary="bad order",
                next_action=NextAction(
                    type="tool", name="get_order", arguments={"order_id": "ORD-MISSING"}
                ),
            ),
            tokens_used=10,
            cost_usd=0.001,
        )
    )
    fail_outcome = run_bounded_loop(
        task="test failure stop",
        model=failing_model,
        tools=_read_registry(),
        budget=LoopBudget(max_iterations=6),
        evaluator=NeverPass(),
        allowlist={"get_order"},
    )
    assert fail_outcome.status == "escalated"
    assert fail_outcome.stop_reason == "repeated_failure_stop"
    assert fail_outcome.state.iterations == 2
