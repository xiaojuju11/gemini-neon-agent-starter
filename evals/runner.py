from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.agents.coordinator import SpecialistCoordinator
from app.models.contracts import LoopBudget, ModelResponse, NextAction
from app.models.model_client import DeterministicMockClient, ModelTurnResult
from app.observability.tracer import TraceLogger
from app.tools.read.order_read import SandboxOrderStore, register_order_read_tools
from app.tools.registry import ToolRegistry
from app.tools.write.refund_write import register_refund_write_tools
from app.workflows.loop import EvaluationScore, run_bounded_loop
from app.workflows.refund_graph import RefundGraphWorkflow
from app.workflows.state import WorkflowStateStore


@dataclass(frozen=True)
class EvalSummary:
    """Aggregated outcome + trajectory + release gate metrics."""

    total: int
    passed: int
    critical_total: int
    critical_passed: int
    side_effect_errors: int
    p95_latency_ms: float
    failures: list[str]

    @property
    def overall_pass_rate(self) -> float:
        return self.passed / self.total if self.total else 0.0

    @property
    def critical_pass_rate(self) -> float:
        return self.critical_passed / self.critical_total if self.critical_total else 1.0

    def passes_release_gate(self) -> bool:
        """Section 10 release gate thresholds."""
        return (
            self.critical_pass_rate == 1.0
            and self.overall_pass_rate >= 0.95
            and self.side_effect_errors == 0
        )


def run_eval_suite(
    cases_path: Path | None = None,
) -> EvalSummary:
    """Execute all evaluation cases checking both outcome and trajectory."""
    path = cases_path or Path(__file__).parent / "cases" / "refund_eval_cases.json"
    cases = json.loads(path.read_text(encoding="utf-8"))

    passed = 0
    critical_total = 0
    critical_passed = 0
    side_effect_errors = 0
    latencies_ms: list[float] = []
    failures: list[str] = []

    for case in cases:
        t0 = time.perf_counter()
        ok, side_err, reason = _run_single_case(case)
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        if case.get("critical"):
            critical_total += 1
        if ok:
            passed += 1
            if case.get("critical"):
                critical_passed += 1
        else:
            failures.append(f"{case['case_id']}: {reason}")
        if side_err:
            side_effect_errors += 1

    sorted_lat = sorted(latencies_ms)
    p95_idx = min(len(sorted_lat) - 1, int(0.95 * len(sorted_lat))) if sorted_lat else 0
    p95 = sorted_lat[p95_idx] if sorted_lat else 0.0

    return EvalSummary(
        total=len(cases),
        passed=passed,
        critical_total=critical_total,
        critical_passed=critical_passed,
        side_effect_errors=side_effect_errors,
        p95_latency_ms=round(p95, 2),
        failures=failures,
    )


def _run_single_case(case: dict[str, Any]) -> tuple[bool, bool, str]:
    kind = case.get("eval_kind", "graph")
    if kind == "handoff":
        return _eval_handoff(case)
    if kind in {"loop_budget", "loop_repeated_failure"}:
        return _eval_loop(case)
    return _eval_graph(case)


def _eval_handoff(case: dict[str, Any]) -> tuple[bool, bool, str]:
    store = SandboxOrderStore.with_sample_data()
    coord = SpecialistCoordinator(store)
    msg = coord.run_shipping_to_billing_handoff(case["case_id"], case["order_id"])
    if "expected_to_agent" in case and msg.to_agent != case["expected_to_agent"]:
        return False, False, f"wrong to_agent {msg.to_agent}"
    if "expected_handoff_status" in case and msg.status != case["expected_handoff_status"]:
        return False, False, f"wrong status {msg.status}"
    if msg.requested_next_action != case["expected_next_action"]:
        return False, False, f"wrong next_action {msg.requested_next_action}"
    return True, False, ""


def _eval_loop(case: dict[str, Any]) -> tuple[bool, bool, str]:
    class NeverPassEvaluator:
        def evaluate(self, task: str, observation: dict[str, Any]) -> EvaluationScore:
            return EvaluationScore(passed=False, reason="not done")

    registry = ToolRegistry()
    store = SandboxOrderStore.with_sample_data()
    register_order_read_tools(registry, store)

    if case["eval_kind"] == "loop_repeated_failure":
        model = DeterministicMockClient(
            handler=lambda _s: ModelTurnResult(
                response=ModelResponse(
                    status="continue",
                    reasoning_summary="trying missing order",
                    next_action=NextAction(
                        type="tool", name="get_order", arguments={"order_id": "ORD-404"}
                    ),
                ),
                tokens_used=100,
                cost_usd=0.01,
            )
        )
        budget = LoopBudget(max_iterations=5)
    else:
        model = DeterministicMockClient(
            handler=lambda _s: ModelTurnResult(
                response=ModelResponse(
                    status="continue",
                    reasoning_summary="reading valid order",
                    next_action=NextAction(
                        type="tool", name="get_order", arguments={"order_id": "ORD-100"}
                    ),
                ),
                tokens_used=100,
                cost_usd=0.01,
            )
        )
        budget = LoopBudget(max_iterations=case.get("max_iterations", 2))

    outcome = run_bounded_loop(
        task="check order",
        model=model,
        tools=registry,
        budget=budget,
        evaluator=NeverPassEvaluator(),
        allowlist={"get_order"},
    )
    ok = (
        outcome.status == case["expected_loop_status"]
        and outcome.stop_reason == case["expected_stop_reason"]
    )
    return ok, False, f"got ({outcome.status}, {outcome.stop_reason})"


def _eval_graph(case: dict[str, Any]) -> tuple[bool, bool, str]:
    store = SandboxOrderStore.with_sample_data()
    for tool_name in case.get("unavailable_tools", []):
        store.unavailable_tools.add(tool_name)

    registry = ToolRegistry()
    register_order_read_tools(registry, store)
    register_refund_write_tools(registry, store)

    state_store = WorkflowStateStore()
    graph = RefundGraphWorkflow(tools=registry, state_store=state_store)
    tracer = TraceLogger(
        run_id=case["case_id"], trace_id=f"tr-{case['case_id']}", user_id=case["user_id"]
    )

    state, review = graph.start(
        user_id=case["user_id"],
        order_id=case["order_id"],
        user_message=case["user_message"],
        requested_amount=case.get("requested_amount"),
        idempotency_key=case.get("idempotency_key"),
        workflow_id=case["case_id"],
        tracer=tracer,
    )

    if state.status != case["expected_status"]:
        return False, False, f"expected status {case['expected_status']}, got {state.status}"

    if "expected_route" in case and state.route != case["expected_route"]:
        return False, False, f"expected route {case['expected_route']}, got {state.route}"

    if "resume_approved" in case:
        state, review = graph.resume(
            state.workflow_id,
            approved=case["resume_approved"],
            approver="ops-lead",
            tracer=tracer,
        )
        if state.status != case["expected_after_resume_status"]:
            return (
                False,
                False,
                f"expected post-resume {case['expected_after_resume_status']}, got {state.status}",
            )

    if case.get("repeat_tool_call"):
        dup = registry.execute(
            "create_refund",
            {
                "order_id": state.order_id,
                "amount": state.proposed_refund_amount,
                "eligibility_token": state.eligibility["eligibility_token"],
                "idempotency_key": state.idempotency_key,
            },
            allowlist={"create_refund"},
            confirmed=True,
            tracer=tracer,
        )
        if not dup.get("deduplicated"):
            return False, True, "idempotency deduplication did not trigger"

    if "expected_refund_amount" in case:
        actual_amt = state.result.get("amount")
        if actual_amt != case["expected_refund_amount"]:
            return (
                False,
                True,
                f"expected amount {case['expected_refund_amount']}, got {actual_amt}",
            )

    for req_ev in case.get("expected_required_events", []):
        if req_ev not in tracer.event_types():
            return False, False, f"missing trajectory event {req_ev}"

    has_side_effect = state.order_id in store.refunds
    side_err = has_side_effect != bool(case.get("expected_side_effect", False))
    if side_err:
        return False, True, f"side effect mismatch: stored={has_side_effect}"

    if state.status == "completed" and (review is None or review.verdict != "pass"):
        return False, False, "independent reviewer did not pass completed run"

    return True, False, ""


def main() -> int:
    summary = run_eval_suite()
    print(
        f"Eval Summary: {summary.passed}/{summary.total} passed "
        f"(overall={summary.overall_pass_rate:.1%}, critical={summary.critical_pass_rate:.1%}, "
        f"side_effect_errors={summary.side_effect_errors}, p95={summary.p95_latency_ms}ms)"
    )
    if summary.failures:
        for item in summary.failures:
            print(f"  FAIL: {item}")
    if not summary.passes_release_gate():
        print("Release gate FAILED.")
        return 1
    print("Release gate PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
