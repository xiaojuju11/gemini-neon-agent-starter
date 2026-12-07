from __future__ import annotations

from typing import Any

from pydantic import Field

from app.models.contracts import StrictModel
from app.tools.read.order_read import SandboxOrderStore, compute_eligibility_token
from app.tools.registry import ToolError, ToolRegistry, ToolSpec


class CreateRefundInput(StrictModel):
    """Strict Section 4 schema for side-effecting refund creation."""

    order_id: str = Field(min_length=1)
    amount: float = Field(gt=0)
    eligibility_token: str = Field(min_length=1)
    idempotency_key: str = Field(min_length=1)


def register_refund_write_tools(registry: ToolRegistry, store: SandboxOrderStore) -> None:
    """Register the narrow, idempotent, confirmation-gated refund write tool."""

    def create_refund(args: CreateRefundInput) -> dict[str, Any]:
        if "create_refund" in store.unavailable_tools:
            raise ToolError("TOOL_UNAVAILABLE", "Refund processor is unavailable.")
        payment = store.payments.get(args.order_id)
        if not payment:
            raise ToolError("PAYMENT_NOT_FOUND", f"No payment found for '{args.order_id}'.")

        max_amount = float(payment["captured_amount"])
        expected_token = compute_eligibility_token(args.order_id, max_amount)
        if args.eligibility_token != expected_token:
            raise ToolError("INVALID_ELIGIBILITY_TOKEN", "Eligibility token verification failed.")
        if args.amount > max_amount:
            raise ToolError(
                "AMOUNT_EXCEEDS_CAPTURED",
                f"Requested {args.amount} exceeds captured amount {max_amount}.",
            )
        if args.order_id in store.refunds:
            raise ToolError("ALREADY_REFUNDED", f"Order '{args.order_id}' was already refunded.")

        refund_record = {
            "refund_id": f"REF-{args.order_id}",
            "order_id": args.order_id,
            "amount": round(args.amount, 2),
            "status": "succeeded",
            "idempotency_key": args.idempotency_key,
            "deduplicated": False,
        }
        store.refunds[args.order_id] = refund_record
        return dict(refund_record)

    registry.register(
        ToolSpec(
            name="create_refund",
            description="Creates a refund only after eligibility has been verified.",
            input_model=CreateRefundInput,
            handler=create_refund,  # type: ignore[arg-type]
            side_effect=True,
            requires_confirmation=True,
        )
    )
