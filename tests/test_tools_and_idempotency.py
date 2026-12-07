from __future__ import annotations

import time

import pytest
from pydantic import BaseModel

from app.tools.read.order_read import (
    SandboxOrderStore,
    compute_eligibility_token,
    register_order_read_tools,
)
from app.tools.registry import ToolError, ToolRegistry, ToolSpec
from app.tools.write.refund_write import register_refund_write_tools


def _build_registry() -> tuple[ToolRegistry, SandboxOrderStore]:
    store = SandboxOrderStore.with_sample_data()
    registry = ToolRegistry()
    register_order_read_tools(registry, store)
    register_refund_write_tools(registry, store)
    return registry, store


def test_strict_schema_rejects_extra_fields() -> None:
    registry, _ = _build_registry()
    with pytest.raises(ToolError) as exc:
        registry.execute("get_order", {"order_id": "ORD-100", "unexpected": True})
    assert exc.value.code == "INVALID_ARGUMENTS"


def test_allowlist_and_confirmation_gates() -> None:
    registry, _ = _build_registry()
    with pytest.raises(ToolError) as exc_allow:
        registry.execute("get_order", {"order_id": "ORD-100"}, allowlist={"get_payment"})
    assert exc_allow.value.code == "TOOL_NOT_ALLOWED"

    token = compute_eligibility_token("ORD-100", 45.0)
    with pytest.raises(ToolError) as exc_conf:
        registry.execute(
            "create_refund",
            {
                "order_id": "ORD-100",
                "amount": 45.0,
                "eligibility_token": token,
                "idempotency_key": "k1",
            },
            confirmed=False,
        )
    assert exc_conf.value.code == "CONFIRMATION_REQUIRED"


def test_idempotency_key_prevents_duplicate_side_effect() -> None:
    registry, store = _build_registry()
    token = compute_eligibility_token("ORD-100", 45.0)
    args = {
        "order_id": "ORD-100",
        "amount": 45.0,
        "eligibility_token": token,
        "idempotency_key": "idem-abc",
    }
    first = registry.execute("create_refund", args, confirmed=True)
    second = registry.execute("create_refund", args, confirmed=True)
    assert first["deduplicated"] is False
    assert second["deduplicated"] is True
    assert len(store.refunds) == 1


def test_tool_timeout_raises_structured_error() -> None:
    class EmptyInput(BaseModel):
        pass

    def slow_tool(_args: EmptyInput) -> dict[str, str]:
        time.sleep(0.2)
        return {"ok": "late"}

    registry = ToolRegistry()
    registry.register(
        ToolSpec(
            name="slow",
            description="slow",
            input_model=EmptyInput,
            handler=slow_tool,  # type: ignore[arg-type]
            timeout_seconds=0.05,
        )
    )
    with pytest.raises(ToolError) as exc:
        registry.execute("slow", {})
    assert exc.value.code == "TOOL_TIMEOUT"
