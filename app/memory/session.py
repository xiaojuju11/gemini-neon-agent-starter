from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class SessionMemoryStore:
    """Tier 1: Runtime session state storing current goals and tool results."""

    sessions: dict[str, dict[str, Any]] = field(default_factory=dict)

    def set(self, session_id: str, key: str, value: Any) -> None:
        """Store an exact value for the active session."""
        self.sessions.setdefault(session_id, {})[key] = value

    def get(self, session_id: str, key: str, default: Any = None) -> Any:
        """Read an exact value from the active session."""
        return self.sessions.get(session_id, {}).get(key, default)

    def snapshot(self, session_id: str) -> dict[str, Any]:
        """Return a shallow copy of the session state."""
        return dict(self.sessions.get(session_id, {}))

    def clear(self, session_id: str) -> None:
        """Clear runtime state when a session expires."""
        self.sessions.pop(session_id, None)
