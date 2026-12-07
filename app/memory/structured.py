from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class StructuredFactStore:
    """Tier 2: Transactional SQLite store for exact, key-addressed facts."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS facts (
                user_id TEXT NOT NULL,
                fact_key TEXT NOT NULL,
                fact_value_json TEXT NOT NULL,
                source TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (user_id, fact_key)
            )
            """
        )
        self._conn.commit()

    def put_fact(self, user_id: str, key: str, value: Any, source: str) -> None:
        """Synchronously persist a confirmed structured fact."""
        now = datetime.now(UTC).isoformat()
        payload = json.dumps(value, ensure_ascii=False)
        self._conn.execute(
            """
            INSERT INTO facts (user_id, fact_key, fact_value_json, source, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(user_id, fact_key) DO UPDATE SET
                fact_value_json = excluded.fact_value_json,
                source = excluded.source,
                updated_at = excluded.updated_at
            """,
            (user_id, key, payload, source, now),
        )
        self._conn.commit()

    def get_fact(self, user_id: str, key: str) -> Any | None:
        """Exact key lookup for a confirmed fact."""
        row = self._conn.execute(
            "SELECT fact_value_json FROM facts WHERE user_id = ? AND fact_key = ?",
            (user_id, key),
        ).fetchone()
        return json.loads(row[0]) if row else None

    def list_facts(self, user_id: str) -> dict[str, Any]:
        """List all confirmed facts for a user."""
        rows = self._conn.execute(
            "SELECT fact_key, fact_value_json FROM facts WHERE user_id = ?",
            (user_id,),
        ).fetchall()
        return {key: json.loads(val) for key, val in rows}

    def delete_fact(self, user_id: str, key: str) -> bool:
        """Allow users to delete a stored fact."""
        cur = self._conn.execute(
            "DELETE FROM facts WHERE user_id = ? AND fact_key = ?",
            (user_id, key),
        )
        self._conn.commit()
        return cur.rowcount > 0

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        self._conn.close()
