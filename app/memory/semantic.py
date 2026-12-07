from __future__ import annotations

import concurrent.futures
import uuid
from datetime import UTC, datetime, timedelta

from app.models.contracts import SemanticMemoryItem


class SemanticMemoryStore:
    """Tier 3: Semantic understanding store with provenance, confidence, TTL, and async writes."""

    def __init__(self, min_confidence: float = 0.70) -> None:
        self._min_confidence = min_confidence
        self._items: dict[str, SemanticMemoryItem] = {}
        self._executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        self._pending_futures: list[concurrent.futures.Future[SemanticMemoryItem | None]] = []

    def upsert(
        self,
        *,
        user_id: str,
        statement: str,
        confidence: float,
        source_session_id: str,
        ttl_days: int | None = None,
        sensitivity: str = "low",
    ) -> SemanticMemoryItem | None:
        """Store or merge a semantic memory only when confidence meets threshold."""
        if confidence < self._min_confidence:
            return None

        now = datetime.now(UTC)
        normalized = statement.strip().lower()
        for existing in self._items.values():
            if existing.user_id == user_id and existing.statement.strip().lower() == normalized:
                if source_session_id not in existing.source_session_ids:
                    existing.source_session_ids.append(source_session_id)
                existing.confidence = max(existing.confidence, confidence)
                existing.last_confirmed_at = now
                if ttl_days is not None:
                    existing.expires_at = now + timedelta(days=ttl_days)
                return existing

        item = SemanticMemoryItem(
            memory_id=f"mem-{uuid.uuid4().hex[:8]}",
            user_id=user_id,
            statement=statement.strip(),
            confidence=confidence,
            source_session_ids=[source_session_id],
            created_at=now,
            last_confirmed_at=now,
            expires_at=now + timedelta(days=ttl_days) if ttl_days is not None else None,
            sensitivity=sensitivity,  # type: ignore[arg-type]
        )
        self._items[item.memory_id] = item
        return item

    def queue_async_extraction(
        self,
        *,
        user_id: str,
        statement: str,
        confidence: float,
        source_session_id: str,
        ttl_days: int | None = None,
    ) -> concurrent.futures.Future[SemanticMemoryItem | None]:
        """Extract semantic memory outside the latency-critical request path."""
        future = self._executor.submit(
            self.upsert,
            user_id=user_id,
            statement=statement,
            confidence=confidence,
            source_session_id=source_session_id,
            ttl_days=ttl_days,
        )
        self._pending_futures.append(future)
        return future

    def flush(self) -> None:
        """Wait for queued async extraction jobs to settle (useful in tests/shutdown)."""
        for future in self._pending_futures:
            future.result()
        self._pending_futures.clear()

    def search(self, user_id: str, query: str, limit: int = 5) -> list[SemanticMemoryItem]:
        """Retrieve non-expired semantic memories ranked by keyword overlap and confidence."""
        now = datetime.now(UTC)
        tokens = set(query.lower().split())
        scored: list[tuple[int, float, SemanticMemoryItem]] = []
        for item in self._items.values():
            if item.user_id != user_id:
                continue
            if item.expires_at is not None and item.expires_at <= now:
                continue
            overlap = len(tokens & set(item.statement.lower().split()))
            if overlap > 0 or not tokens:
                scored.append((overlap, item.confidence, item))
        scored.sort(key=lambda row: (row[0], row[1]), reverse=True)
        return [row[2] for row in scored[:limit]]

    def inspect_user_memories(self, user_id: str) -> list[SemanticMemoryItem]:
        """Allow users to inspect all their non-expired semantic memories."""
        now = datetime.now(UTC)
        return [
            item
            for item in self._items.values()
            if item.user_id == user_id and (item.expires_at is None or item.expires_at > now)
        ]

    def correct_memory(self, memory_id: str, new_statement: str) -> SemanticMemoryItem | None:
        """Allow users to correct a semantic memory statement."""
        item = self._items.get(memory_id)
        if not item:
            return None
        item.statement = new_statement.strip()
        item.last_confirmed_at = datetime.now(UTC)
        item.confidence = 1.0
        return item

    def delete_memory(self, memory_id: str) -> bool:
        """Allow users to delete a semantic memory."""
        return self._items.pop(memory_id, None) is not None

    def close(self) -> None:
        """Flush and shut down background extraction worker."""
        self.flush()
        self._executor.shutdown(wait=True)
