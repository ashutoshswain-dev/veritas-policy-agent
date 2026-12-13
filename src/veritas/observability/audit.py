from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel


class AuditEvent(BaseModel):
    event_id: int
    recorded_at: str
    thread_id: str
    request_id: str
    actor_key_id: str
    actor_role: str
    event_type: str
    payload: dict[str, Any]


class AuditLedger:
    """Append-only audit event log and durable idempotency store persisted in SQLite."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS audit_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    recorded_at TEXT NOT NULL,
                    thread_id TEXT NOT NULL,
                    request_id TEXT NOT NULL,
                    actor_key_id TEXT NOT NULL,
                    actor_role TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_audit_thread_id
                ON audit_events (thread_id, event_id);

                CREATE TABLE IF NOT EXISTS idempotency_records (
                    cache_key TEXT PRIMARY KEY,
                    response_json TEXT NOT NULL,
                    recorded_at TEXT NOT NULL
                );
                """
            )

    def get_idempotent_response(self, cache_key: str) -> str | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT response_json FROM idempotency_records WHERE cache_key = ?",
                (cache_key,),
            ).fetchone()
        return str(row["response_json"]) if row is not None else None

    def save_idempotent_response(self, cache_key: str, response_json: str) -> None:
        now = datetime.now(UTC).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO idempotency_records (
                    cache_key, response_json, recorded_at
                ) VALUES (?, ?, ?)
                """,
                (cache_key, response_json, now),
            )

    def append_event(
        self,
        *,
        thread_id: str,
        request_id: str,
        actor_key_id: str,
        actor_role: str,
        event_type: str,
        payload: dict[str, Any],
    ) -> AuditEvent:
        now = datetime.now(UTC).isoformat()
        serialized = json.dumps(payload, default=str)
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO audit_events (
                    recorded_at, thread_id, request_id,
                    actor_key_id, actor_role, event_type, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (now, thread_id, request_id, actor_key_id, actor_role, event_type, serialized),
            )
            event_id = int(cur.lastrowid or 0)

        return AuditEvent(
            event_id=event_id,
            recorded_at=now,
            thread_id=thread_id,
            request_id=request_id,
            actor_key_id=actor_key_id,
            actor_role=actor_role,
            event_type=event_type,
            payload=payload,
        )

    def list_events_for_thread(self, thread_id: str) -> list[AuditEvent]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM audit_events
                WHERE thread_id = ?
                ORDER BY event_id ASC
                """,
                (thread_id,),
            ).fetchall()

        return [
            AuditEvent(
                event_id=row["event_id"],
                recorded_at=row["recorded_at"],
                thread_id=row["thread_id"],
                request_id=row["request_id"],
                actor_key_id=row["actor_key_id"],
                actor_role=row["actor_role"],
                event_type=row["event_type"],
                payload=json.loads(row["payload_json"]),
            )
            for row in rows
        ]
