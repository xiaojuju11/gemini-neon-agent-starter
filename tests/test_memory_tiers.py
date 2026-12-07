from __future__ import annotations

from app.memory.artifacts import ArtifactStore
from app.memory.semantic import SemanticMemoryStore
from app.memory.session import SessionMemoryStore
from app.memory.structured import StructuredFactStore


def test_four_memory_tiers_work_independently() -> None:
    session = SessionMemoryStore()
    session.set("sess-1", "goal", "refund ORD-100")
    assert session.get("sess-1", "goal") == "refund ORD-100"

    facts = StructuredFactStore()
    facts.put_fact("user-1", "tier", "vip", source="crm")
    assert facts.get_fact("user-1", "tier") == "vip"
    assert facts.delete_fact("user-1", "tier") is True
    assert facts.get_fact("user-1", "tier") is None
    facts.close()

    semantic = SemanticMemoryStore(min_confidence=0.75)
    assert (
        semantic.upsert(
            user_id="user-1",
            statement="Weak signal",
            confidence=0.40,
            source_session_id="sess-1",
        )
        is None
    )
    semantic.queue_async_extraction(
        user_id="user-1",
        statement="Prefers concise technical answers",
        confidence=0.88,
        source_session_id="sess-1",
        ttl_days=30,
    )
    semantic.flush()
    hits = semantic.search("user-1", "concise technical")
    assert len(hits) == 1
    assert hits[0].source_session_ids == ["sess-1"]

    corrected = semantic.correct_memory(hits[0].memory_id, "Prefers Chinese concise answers")
    assert corrected is not None and corrected.confidence == 1.0
    assert semantic.delete_memory(hits[0].memory_id) is True
    semantic.close()

    artifacts = ArtifactStore()
    ref = artifacts.put_bytes("user-1", "text/plain", b"receipt-payload")
    assert ref.uri.startswith("artifact://")
    assert artifacts.get_bytes(ref.artifact_id) == b"receipt-payload"
