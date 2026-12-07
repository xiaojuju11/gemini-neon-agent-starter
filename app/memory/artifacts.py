from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime


@dataclass(frozen=True)
class ArtifactRef:
    """Explicit pointer to a raw artifact stored outside prompt memory."""

    artifact_id: str
    owner_id: str
    media_type: str
    uri: str
    size_bytes: int
    created_at: datetime


@dataclass
class ArtifactStore:
    """Tier 4: Object-style store keeping raw media/files out of model memory."""

    blobs: dict[str, bytes] = field(default_factory=dict)
    refs: dict[str, ArtifactRef] = field(default_factory=dict)

    def put_bytes(self, owner_id: str, media_type: str, content: bytes) -> ArtifactRef:
        """Store raw bytes and return an explicit reference."""
        digest = hashlib.sha256(content).hexdigest()[:12]
        artifact_id = f"art-{digest}"
        ref = ArtifactRef(
            artifact_id=artifact_id,
            owner_id=owner_id,
            media_type=media_type,
            uri=f"artifact://{artifact_id}",
            size_bytes=len(content),
            created_at=datetime.now(UTC),
        )
        self.blobs[artifact_id] = content
        self.refs[artifact_id] = ref
        return ref

    def get_bytes(self, artifact_id: str) -> bytes | None:
        """Fetch raw bytes by explicit artifact ID."""
        return self.blobs.get(artifact_id)
