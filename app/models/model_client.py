from __future__ import annotations

import json
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.models.contracts import ModelResponse


@dataclass
class ModelTurnResult:
    """Wrapper carrying the validated response plus token/cost telemetry."""

    response: ModelResponse
    tokens_used: int = 0
    cost_usd: float = 0.0


class ModelClient(Protocol):
    """Framework-agnostic reasoning model interface."""

    model_version: str

    def act(self, state: dict[str, Any]) -> ModelTurnResult:
        """Propose the next validated action given current workflow state."""
        ...


@dataclass
class DeterministicMockClient:
    """Offline mock model client for deterministic unit tests and evals."""

    handler: Callable[[dict[str, Any]], ModelTurnResult]
    model_version: str = "gemini-neon-4-mock"
    calls: list[dict[str, Any]] = field(default_factory=list)

    def act(self, state: dict[str, Any]) -> ModelTurnResult:
        """Invoke the configured handler and record state snapshots."""
        self.calls.append(state)
        return self.handler(state)


class GeminiGenAIClient:
    """Optional adapter for Google's `google-genai` SDK."""

    def __init__(
        self,
        model_version: str = "gemini-2.5-pro",
        system_prompt: str = "",
        api_key: str | None = None,
    ) -> None:
        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise RuntimeError(
                "Install optional `gemini` dependency (`uv sync --extra gemini`) to use "
                "GeminiGenAIClient."
            ) from exc

        key = api_key or os.environ.get("GEMINI_API_KEY")
        if not key:
            raise RuntimeError("GEMINI_API_KEY is required when using GeminiGenAIClient.")

        self.model_version = model_version
        self._system_prompt = system_prompt
        self._client = genai.Client(api_key=key)
        self._types = types

    def act(self, state: dict[str, Any]) -> ModelTurnResult:
        """Request structured JSON matching `ModelResponse` from Gemini."""
        prompt = json.dumps(state, default=str, ensure_ascii=False)
        config = self._types.GenerateContentConfig(
            system_instruction=self._system_prompt or None,
            response_mime_type="application/json",
            response_schema=ModelResponse,
        )
        raw = self._client.models.generate_content(
            model=self.model_version,
            contents=prompt,
            config=config,
        )
        parsed = ModelResponse.model_validate_json(raw.text)
        usage = getattr(raw, "usage_metadata", None)
        tokens = int(getattr(usage, "total_token_count", 0) or 0)
        return ModelTurnResult(response=parsed, tokens_used=tokens, cost_usd=tokens * 1e-6)
