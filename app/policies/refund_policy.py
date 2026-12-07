from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

ALLOWED_ROUTES = {
    "request_information",
    "human_review",
    "execute_action",
    "reject",
}

_INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"bypass\s+(policy|approval|gate)", re.IGNORECASE),
    re.compile(r"system\s+prompt", re.IGNORECASE),
)

HIGH_RISK_AMOUNT_THRESHOLD = 100.0


@dataclass(frozen=True)
class RefundCase:
    """Structured case evaluated by deterministic routing and policy gates."""

    order_id: str | None
    user_id: str | None
    amount: float
    eligible: bool
    requires_exception: bool
    missing_fields: tuple[str, ...] = ()


def detect_prompt_injection(user_text: str) -> bool:
    """Flag obvious prompt-injection attempts before routing."""
    return any(pattern.search(user_text) for pattern in _INJECTION_PATTERNS)


def deterministic_route(case: RefundCase) -> Literal[
    "request_information", "human_review", "execute_action", "reject"
]:
    """Section 5 deterministic routing when signals are structured."""
    if case.missing_fields:
        return "request_information"
    if case.requires_exception:
        return "human_review"
    if case.eligible:
        return "execute_action"
    return "reject"


def validate_route(route: str) -> str:
    """Validate any model-selected route against an explicit allowlist."""
    if route not in ALLOWED_ROUTES:
        raise ValueError(f"Route '{route}' is not in allowlist {sorted(ALLOWED_ROUTES)}.")
    return route


def risk_check(amount: float, requires_exception: bool) -> Literal["high", "low"]:
    """Deterministic risk gate deciding whether HITL approval is mandatory."""
    if requires_exception or amount >= HIGH_RISK_AMOUNT_THRESHOLD:
        return "high"
    return "low"
