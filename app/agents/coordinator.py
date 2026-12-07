from __future__ import annotations

from app.models.contracts import HandoffMessage
from app.tools.read.order_read import SandboxOrderStore


class SpecialistCoordinator:
    """Demonstrates Section 7 structured handoffs between Shipping and Billing specialists."""

    def __init__(self, store: SandboxOrderStore) -> None:
        self.store = store

    def run_shipping_to_billing_handoff(self, task_id: str, order_id: str) -> HandoffMessage:
        """Shipping specialist verifies order state and hands structured facts to Billing."""
        order = self.store.orders.get(order_id)
        history = self.store.histories.get(order_id, [])
        if not order:
            return HandoffMessage(
                task_id=task_id,
                from_agent="shipping_agent",
                to_agent="billing_agent",
                status="blocked",
                facts={},
                evidence=[],
                uncertainties=[f"Order {order_id} not found"],
                requested_next_action="request_order_id",
            )

        carrier_lost = any(item.get("event") == "carrier_lost_investigating" for item in history)
        return HandoffMessage(
            task_id=task_id,
            from_agent="shipping_agent",
            to_agent="billing_agent",
            status="completed",
            facts={
                "order_id": order_id,
                "order_status": order["status"],
                "carrier_lost": carrier_lost,
            },
            evidence=[f"order-store:{order_id}", f"history-events:{len(history)}"],
            uncertainties=["carrier_investigation_pending"] if carrier_lost else [],
            requested_next_action="check_refund_eligibility",
        )
