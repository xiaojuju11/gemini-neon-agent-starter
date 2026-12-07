from __future__ import annotations

from typing import Any

from app.models.contracts import TraceEvent

_SENSITIVE_KEYS = ("secret", "token", "password", "api_key", "authorization", "credential")


def redact_sensitive(data: Any) -> Any:
    """Recursively mask sensitive keys so secrets never enter logs."""
    if isinstance(data, dict):
        return {
            key: ("***REDACTED***" if _is_sensitive_key(key) else redact_sensitive(val))
            for key, val in data.items()
        }
    if isinstance(data, list):
        return [redact_sensitive(item) for item in data]
    return data


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    if lowered == "eligibility_token":
        # Non-secret domain workflow token; keep traceable while redacting auth secrets.
        return False
    return any(marker in lowered for marker in _SENSITIVE_KEYS)


class TraceLogger:
    """In-memory trace collector emitting Section 12 lifecycle events."""

    def __init__(
        self,
        run_id: str,
        trace_id: str,
        user_id: str,
        model_version: str = "gemini-neon-4",
        prompt_version: str = "v1",
        tool_version: str = "v1",
    ) -> None:
        self.run_id = run_id
        self.trace_id = trace_id
        self.user_id = user_id
        self.model_version = model_version
        self.prompt_version = prompt_version
        self.tool_version = tool_version
        self.events: list[TraceEvent] = []

    def emit(
        self,
        event_type: str,
        payload: dict[str, Any] | None = None,
        latency_ms: float = 0.0,
    ) -> TraceEvent:
        """Record a redacted trace event."""
        event = TraceEvent(
            event_type=event_type,  # type: ignore[arg-type]
            run_id=self.run_id,
            trace_id=self.trace_id,
            user_id=self.user_id,
            latency_ms=latency_ms,
            model_version=self.model_version,
            prompt_version=self.prompt_version,
            tool_version=self.tool_version,
            payload=redact_sensitive(payload or {}),
        )
        self.events.append(event)
        return event

    def event_types(self) -> list[str]:
        """Return emitted event types in order."""
        return [event.event_type for event in self.events]
