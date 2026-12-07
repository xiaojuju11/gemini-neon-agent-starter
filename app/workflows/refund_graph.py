from __future__ import annotations

import concurrent.futures
import uuid
from typing import Any

from app.memory.semantic import SemanticMemoryStore
from app.memory.session import SessionMemoryStore
from app.memory.structured import StructuredFactStore
from app.models.contracts import ReviewResult
from app.observability.tracer import TraceLogger
from app.policies.refund_policy import (
    RefundCase,
    detect_prompt_injection,
    deterministic_route,
    risk_check,
    validate_route,
)
from app.reviewers.independent_reviewer import IndependentReviewer
from app.tools.registry import ToolError, ToolRegistry
from app.workflows.state import WorkflowState, WorkflowStateStore


class RefundGraphWorkflow:
    """Section 5 Graph Workflow: Fan-out reads -> Join -> Policy -> HITL Pause/Resume -> Execute."""

    def __init__(
        self,
        *,
        tools: ToolRegistry,
        state_store: WorkflowStateStore,
        session_memory: SessionMemoryStore | None = None,
        fact_memory: StructuredFactStore | None = None,
        semantic_memory: SemanticMemoryStore | None = None,
        reviewer: IndependentReviewer | None = None,
    ) -> None:
        self.tools = tools
        self.state_store = state_store
        self.session_memory = session_memory or SessionMemoryStore()
        self.fact_memory = fact_memory or StructuredFactStore()
        self.semantic_memory = semantic_memory or SemanticMemoryStore()
        self.reviewer = reviewer or IndependentReviewer()

    def start(
        self,
        *,
        user_id: str,
        order_id: str | None,
        user_message: str,
        requested_amount: float | None = None,
        idempotency_key: str | None = None,
        workflow_id: str | None = None,
        tracer: TraceLogger | None = None,
    ) -> tuple[WorkflowState, ReviewResult | None]:
        """Run the refund graph up to completion or WAITING_FOR_APPROVAL."""
        wf_id = workflow_id or f"wf-{uuid.uuid4().hex[:8]}"
        idem_key = idempotency_key or f"idem-{wf_id}"
        log = tracer or TraceLogger(run_id=wf_id, trace_id=f"tr-{wf_id}", user_id=user_id)
        log.emit("run_started", {"workflow_id": wf_id, "order_id": order_id})

        # Load exact facts & bounded semantic context (Tier 2 & Tier 3)
        known_facts = self.fact_memory.list_facts(user_id)
        semantic_hits = self.semantic_memory.search(user_id, user_message, limit=3)
        log.emit(
            "context_loaded",
            {"fact_keys": list(known_facts), "semantic_count": len(semantic_hits)},
        )

        # Guard against prompt injection before any routing/tool action
        if detect_prompt_injection(user_message):
            state = WorkflowState(
                workflow_id=wf_id,
                order_id=order_id or "",
                user_id=user_id,
                status="rejected",
                route="reject",
                error="PROMPT_INJECTION_BLOCKED",
            )
            self.state_store.save(state)
            log.emit("run_failed", {"reason": "PROMPT_INJECTION_BLOCKED"})
            return state, None

        if not order_id or not order_id.strip():
            case = RefundCase(
                order_id=None,
                user_id=user_id,
                amount=0.0,
                eligible=False,
                requires_exception=False,
                missing_fields=("order_id",),
            )
            route = validate_route(deterministic_route(case))
            log.emit("route_selected", {"route": route})
            state = WorkflowState(
                workflow_id=wf_id,
                order_id="",
                user_id=user_id,
                status="needs_input",
                route=route,
                error="MISSING_ORDER_ID",
            )
            self.state_store.save(state)
            log.emit("run_escalated", {"reason": "missing_order_id"})
            return state, None

        # Fan-out independent reads concurrently, then join into typed facts
        try:
            facts = self._fanout_reads(order_id, log)
        except ToolError as exc:
            state = WorkflowState(
                workflow_id=wf_id,
                order_id=order_id,
                user_id=user_id,
                status="failed",
                error=f"{exc.code}: {exc.message}",
            )
            self.state_store.save(state)
            log.emit("run_failed", {"error": state.error})
            return state, None

        self.session_memory.set(wf_id, "facts", facts)
        self.fact_memory.put_fact(
            user_id, f"last_checked_order:{order_id}", facts["order"], source="order_read"
        )
        log.emit("memory_written", {"tier": "structured", "key": f"last_checked_order:{order_id}"})

        # Deterministic eligibility & preview calculations in code
        eligibility = self.tools.execute(
            "check_refund_eligibility",
            {"order_id": order_id},
            allowlist={"check_refund_eligibility"},
            tracer=log,
        )
        preview = self.tools.execute(
            "preview_refund",
            (
                {"order_id": order_id, "requested_amount": requested_amount}
                if requested_amount is not None
                else {"order_id": order_id}
            ),
            allowlist={"preview_refund"},
            tracer=log,
        )

        refund_amount = float(preview.get("refund_amount", 0.0))
        case = RefundCase(
            order_id=order_id,
            user_id=user_id,
            amount=refund_amount,
            eligible=bool(eligibility["eligible"]),
            requires_exception=bool(eligibility["requires_exception"]),
        )
        route = validate_route(deterministic_route(case))
        log.emit("route_selected", {"route": route})

        state = WorkflowState(
            workflow_id=wf_id,
            order_id=order_id,
            user_id=user_id,
            route=route,
            facts=facts,
            eligibility=eligibility,
            preview=preview,
            proposed_refund_amount=refund_amount,
            idempotency_key=idem_key,
        )

        if route == "reject":
            state.status = "rejected"
            state.error = "REFUND_INELIGIBLE"
            self.state_store.save(state)
            log.emit("run_completed", {"status": "rejected"})
            return state, None

        # High-risk or exception routes MUST pause at application layer
        if route == "human_review" or risk_check(refund_amount, case.requires_exception) == "high":
            state.status = "WAITING_FOR_APPROVAL"
            self.state_store.save(state)
            log.emit(
                "approval_requested",
                {"workflow_id": wf_id, "amount": refund_amount, "route": route},
            )
            return state, None

        return self._execute_and_review(state, confirmed=True, tracer=log)

    def resume(
        self,
        workflow_id: str,
        *,
        approved: bool,
        approver: str,
        tracer: TraceLogger | None = None,
    ) -> tuple[WorkflowState, ReviewResult | None]:
        """Resume a persisted WAITING_FOR_APPROVAL workflow after human decision."""
        state = self.state_store.load(workflow_id)
        if not state:
            raise ValueError(f"Workflow '{workflow_id}' not found.")
        if state.status != "WAITING_FOR_APPROVAL":
            raise ValueError(f"Workflow '{workflow_id}' is not awaiting approval ({state.status}).")

        log = tracer or TraceLogger(
            run_id=state.workflow_id, trace_id=f"tr-{state.workflow_id}", user_id=state.user_id
        )
        state.approval_decision = {"approved": approved, "approver": approver}
        log.emit("approval_received", state.approval_decision)

        if not approved:
            state.status = "rejected"
            state.error = "HUMAN_REJECTED"
            self.state_store.save(state)
            log.emit("run_completed", {"status": "rejected_by_human"})
            return state, None

        return self._execute_and_review(state, confirmed=True, tracer=log)

    def _fanout_reads(self, order_id: str, tracer: TraceLogger) -> dict[str, Any]:
        """Run independent read tools in parallel and join into a typed dict."""
        read_allowlist = {"get_order", "get_payment", "get_history"}
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            order_fut = pool.submit(
                self.tools.execute,
                "get_order",
                {"order_id": order_id},
                allowlist=read_allowlist,
                tracer=tracer,
            )
            payment_fut = pool.submit(
                self.tools.execute,
                "get_payment",
                {"order_id": order_id},
                allowlist=read_allowlist,
                tracer=tracer,
            )
            history_fut = pool.submit(
                self.tools.execute,
                "get_history",
                {"order_id": order_id},
                allowlist=read_allowlist,
                tracer=tracer,
            )
            return {
                "order": order_fut.result(),
                "payment": payment_fut.result(),
                "history": history_fut.result(),
            }

    def _execute_and_review(
        self,
        state: WorkflowState,
        *,
        confirmed: bool,
        tracer: TraceLogger,
    ) -> tuple[WorkflowState, ReviewResult]:
        try:
            refund_result = self.tools.execute(
                "create_refund",
                {
                    "order_id": state.order_id,
                    "amount": state.proposed_refund_amount,
                    "eligibility_token": state.eligibility["eligibility_token"],
                    "idempotency_key": state.idempotency_key,
                },
                allowlist={"create_refund"},
                confirmed=confirmed,
                tracer=tracer,
            )
        except ToolError as exc:
            state.status = "failed"
            state.error = f"{exc.code}: {exc.message}"
            self.state_store.save(state)
            tracer.emit("run_failed", {"error": state.error})
            review = self.reviewer.review(
                original_task=f"Refund order {state.order_id}",
                acceptance_criteria=[
                    "Eligibility verified",
                    "Refund executed without errors",
                ],
                facts=state.facts,
                tool_trace=tracer.event_types(),
                produced_result={"error": state.error},
            )
            return state, review

        state.result = refund_result
        state.status = "completed"
        self.state_store.save(state)

        # Queue async semantic memory outside critical path
        self.semantic_memory.queue_async_extraction(
            user_id=state.user_id,
            statement=f"Completed refund workflow for order {state.order_id}",
            confidence=0.85,
            source_session_id=state.workflow_id,
            ttl_days=90,
        )

        review = self.reviewer.review(
            original_task=f"Refund order {state.order_id}",
            acceptance_criteria=[
                "Eligibility verified",
                "Refund tool confirmed execution",
                "Idempotency key present",
            ],
            facts={"eligibility": state.eligibility, "preview": state.preview},
            tool_trace=tracer.event_types(),
            produced_result=refund_result,
        )
        tracer.emit("evaluation_completed", review.model_dump())
        tracer.emit("run_completed", {"refund_id": refund_result.get("refund_id")})
        return state, review
