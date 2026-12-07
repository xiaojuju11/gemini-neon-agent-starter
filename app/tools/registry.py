from __future__ import annotations

import concurrent.futures
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError

from app.observability.tracer import TraceLogger


class ToolError(Exception):
    """Structured tool error with explicit error code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ToolSpec:
    """Contract between the reasoning model and a narrow tool implementation."""

    name: str
    description: str
    input_model: type[BaseModel]
    handler: Callable[[BaseModel], dict[str, Any]]
    side_effect: bool = False
    requires_confirmation: bool = False
    timeout_seconds: float = 5.0


class ToolRegistry:
    """Validates, executes, timeouts, and deduplicates registered tools."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}
        self._idempotency_cache: dict[tuple[str, str], dict[str, Any]] = {}

    def register(self, spec: ToolSpec) -> None:
        """Register a narrow tool specification."""
        self._tools[spec.name] = spec

    def names(self) -> set[str]:
        """Return registered tool names."""
        return set(self._tools)

    def execute(
        self,
        name: str,
        raw_args: dict[str, Any],
        *,
        allowlist: set[str] | None = None,
        confirmed: bool = False,
        tracer: TraceLogger | None = None,
    ) -> dict[str, Any]:
        """Validate arguments, enforce allowlists/confirmations, and run with timeout."""
        if allowlist is not None and name not in allowlist:
            raise ToolError("TOOL_NOT_ALLOWED", f"Tool '{name}' is outside action allowlist.")
        if name not in self._tools:
            raise ToolError("UNKNOWN_TOOL", f"Tool '{name}' is not registered.")

        spec = self._tools[name]
        if tracer:
            tracer.emit("tool_requested", {"tool": name, "arguments": raw_args})

        try:
            validated = spec.input_model.model_validate(raw_args)
        except ValidationError as exc:
            raise ToolError("INVALID_ARGUMENTS", str(exc)) from exc

        if spec.side_effect and spec.requires_confirmation and not confirmed:
            raise ToolError(
                "CONFIRMATION_REQUIRED",
                f"Side-effect tool '{name}' requires explicit confirmation.",
            )

        idem_key = getattr(validated, "idempotency_key", None)
        if spec.side_effect and idem_key:
            cache_key = (name, idem_key)
            if cache_key in self._idempotency_cache:
                cached = dict(self._idempotency_cache[cache_key])
                cached["deduplicated"] = True
                if tracer:
                    tracer.emit("tool_validated", {"tool": name, "deduplicated": True})
                    tracer.emit("tool_completed", {"tool": name, "result": cached})
                return cached

        if tracer:
            tracer.emit("tool_validated", {"tool": name, "side_effect": spec.side_effect})

        start = time.perf_counter()
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(spec.handler, validated)
            try:
                result = future.result(timeout=spec.timeout_seconds)
            except concurrent.futures.TimeoutError as exc:
                raise ToolError(
                    "TOOL_TIMEOUT",
                    f"Tool '{name}' exceeded timeout ({spec.timeout_seconds}s).",
                ) from exc

        latency_ms = (time.perf_counter() - start) * 1000.0
        result_with_trace = {
            **result,
            "trace_id": tracer.trace_id if tracer else "local-trace",
        }
        if spec.side_effect and idem_key:
            self._idempotency_cache[(name, idem_key)] = dict(result_with_trace)

        if tracer:
            tracer.emit(
                "tool_completed",
                {"tool": name, "result": result_with_trace},
                latency_ms=latency_ms,
            )
        return result_with_trace
