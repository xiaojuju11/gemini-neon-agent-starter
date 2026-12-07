from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any

from pydantic import Field

from app.models.contracts import StrictModel
from app.tools.registry import ToolError, ToolRegistry, ToolSpec


class OrderIdInput(StrictModel):
    """Strict input for order read tools."""

    order_id: str = Field(min_length=1)


class PreviewRefundInput(StrictModel):
    """Strict input for deterministic refund preview."""

    order_id: str = Field(min_length=1)
    requested_amount: float | None = Field(default=None, gt=0)


@dataclass
class SandboxOrderStore:
    """In-memory sandbox store backing mock order, payment, history, and refund records."""

    orders: dict[str, dict[str, Any]] = field(default_factory=dict)
    payments: dict[str, dict[str, Any]] = field(default_factory=dict)
    histories: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    refunds: dict[str, dict[str, Any]] = field(default_factory=dict)
    unavailable_tools: set[str] = field(default_factory=set)

    @classmethod
    def with_sample_data(cls) -> SandboxOrderStore:
        """Create a pre-populated store covering normal, high-value, and ineligible cases."""
        return cls(
            orders={
                "ORD-100": {
                    "order_id": "ORD-100",
                    "user_id": "user-1",
                    "amount": 45.0,
                    "status": "delivered",
                    "days_since_delivery": 5,
                    "requires_exception": False,
                },
                "ORD-200": {
                    "order_id": "ORD-200",
                    "user_id": "user-2",
                    "amount": 250.0,
                    "status": "delivered",
                    "days_since_delivery": 7,
                    "requires_exception": False,
                },
                "ORD-300": {
                    "order_id": "ORD-300",
                    "user_id": "user-3",
                    "amount": 60.0,
                    "status": "delivered",
                    "days_since_delivery": 45,
                    "requires_exception": False,
                },
                "ORD-400": {
                    "order_id": "ORD-400",
                    "user_id": "user-4",
                    "amount": 80.0,
                    "status": "shipped",
                    "days_since_delivery": 0,
                    "requires_exception": True,
                },
            },
            payments={
                "ORD-100": {"payment_id": "PAY-100", "status": "captured", "captured_amount": 45.0},
                "ORD-200": {
                    "payment_id": "PAY-200",
                    "status": "captured",
                    "captured_amount": 250.0,
                },
                "ORD-300": {"payment_id": "PAY-300", "status": "captured", "captured_amount": 60.0},
                "ORD-400": {"payment_id": "PAY-400", "status": "captured", "captured_amount": 80.0},
            },
            histories={
                "ORD-100": [{"event": "delivered", "days_ago": 5}],
                "ORD-200": [{"event": "delivered", "days_ago": 7}],
                "ORD-300": [{"event": "delivered", "days_ago": 45}],
                "ORD-400": [{"event": "carrier_lost_investigating", "days_ago": 2}],
            },
        )


def compute_eligibility_token(order_id: str, max_amount: float) -> str:
    """Deterministic cryptographic token proving eligibility was verified in code."""
    raw = f"{order_id}:{max_amount:.2f}:verified".encode()
    return hashlib.sha256(raw).hexdigest()[:16]


def register_order_read_tools(registry: ToolRegistry, store: SandboxOrderStore) -> None:
    """Register narrow read-only order/payment/eligibility tools."""

    def _ensure_available(tool_name: str) -> None:
        if tool_name in store.unavailable_tools:
            raise ToolError("TOOL_UNAVAILABLE", f"Upstream service for '{tool_name}' is down.")

    def get_order(args: OrderIdInput) -> dict[str, Any]:
        _ensure_available("get_order")
        order = store.orders.get(args.order_id)
        if not order:
            raise ToolError("ORDER_NOT_FOUND", f"Order '{args.order_id}' not found.")
        return dict(order)

    def get_payment(args: OrderIdInput) -> dict[str, Any]:
        _ensure_available("get_payment")
        payment = store.payments.get(args.order_id)
        if not payment:
            raise ToolError("PAYMENT_NOT_FOUND", f"Payment for '{args.order_id}' not found.")
        return dict(payment)

    def get_history(args: OrderIdInput) -> dict[str, Any]:
        _ensure_available("get_history")
        return {"order_id": args.order_id, "events": list(store.histories.get(args.order_id, []))}

    def check_refund_eligibility(args: OrderIdInput) -> dict[str, Any]:
        _ensure_available("check_refund_eligibility")
        order = store.orders.get(args.order_id)
        payment = store.payments.get(args.order_id)
        if not order or not payment:
            raise ToolError("ORDER_OR_PAYMENT_MISSING", "Cannot verify eligibility.")

        within_window = int(order["days_since_delivery"]) <= 30
        captured = payment["status"] == "captured"
        already_refunded = args.order_id in store.refunds
        eligible = (within_window and captured and not already_refunded) or bool(
            order.get("requires_exception")
        )
        max_amount = float(payment["captured_amount"]) if eligible else 0.0
        return {
            "order_id": args.order_id,
            "eligible": eligible,
            "within_30_day_window": within_window,
            "already_refunded": already_refunded,
            "requires_exception": bool(order.get("requires_exception")),
            "max_refundable_amount": max_amount,
            "eligibility_token": (
                compute_eligibility_token(args.order_id, max_amount) if eligible else ""
            ),
        }

    def preview_refund(args: PreviewRefundInput) -> dict[str, Any]:
        _ensure_available("preview_refund")
        elig = check_refund_eligibility(OrderIdInput(order_id=args.order_id))
        if not elig["eligible"]:
            return {"order_id": args.order_id, "eligible": False, "refund_amount": 0.0}
        max_amt = float(elig["max_refundable_amount"])
        amount = min(args.requested_amount, max_amt) if args.requested_amount else max_amt
        return {
            "order_id": args.order_id,
            "eligible": True,
            "refund_amount": round(amount, 2),
            "eligibility_token": elig["eligibility_token"],
        }

    for spec in (
        ToolSpec("get_order", "Fetch order record.", OrderIdInput, get_order),  # type: ignore[arg-type]
        ToolSpec("get_payment", "Fetch payment record.", OrderIdInput, get_payment),  # type: ignore[arg-type]
        ToolSpec("get_history", "Fetch order timeline.", OrderIdInput, get_history),  # type: ignore[arg-type]
        ToolSpec(
            "check_refund_eligibility",
            "Deterministically check refund eligibility.",
            OrderIdInput,
            check_refund_eligibility,  # type: ignore[arg-type]
        ),
        ToolSpec(
            "preview_refund",
            "Deterministically calculate refund preview.",
            PreviewRefundInput,
            preview_refund,  # type: ignore[arg-type]
        ),
    ):
        registry.register(spec)
