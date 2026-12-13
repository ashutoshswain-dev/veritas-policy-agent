from __future__ import annotations

import hashlib
import hmac
import json
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel

_GENESIS_HASH = "GENESIS"
_DEFAULT_HMAC_KEY = b"veritas-local-dev-audit-hmac-key"


class AuditEvent(BaseModel):
    event_id: int
    recorded_at: str
    thread_id: str
    request_id: str
    actor_key_id: str
    actor_role: str
    event_type: str
    payload: dict[str, Any]
    prev_hash: str = _GENESIS_HASH
    event_hash: str = ""


class AuditLedger:
    """Tamper-evident, HMAC hash-chained audit event log and durable idempotency store."""

    def __init__(self, db_path: Path | str, hmac_secret: str | bytes | None = None) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        if hmac_secret is not None:
            self._hmac_key = (
                hmac_secret.encode("utf-8") if isinstance(hmac_secret, str) else hmac_secret
            )
        else:
            env_secret = os.environ.get("VERITAS_AUDIT_HMAC_SECRET", "").strip()
            self._hmac_key = env_secret.encode("utf-8") if env_secret else _DEFAULT_HMAC_KEY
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
                    payload_json TEXT NOT NULL,
                    prev_hash TEXT NOT NULL DEFAULT 'GENESIS',
                    event_hash TEXT NOT NULL DEFAULT ''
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
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(audit_events)").fetchall()
            }
            if "prev_hash" not in cols:
                conn.execute(
                    "ALTER TABLE audit_events ADD COLUMN prev_hash TEXT NOT NULL DEFAULT 'GENESIS'"
                )
            if "event_hash" not in cols:
                conn.execute(
                    "ALTER TABLE audit_events ADD COLUMN event_hash TEXT NOT NULL DEFAULT ''"
                )

    def _compute_hash(
        self,
        *,
        recorded_at: str,
        thread_id: str,
        request_id: str,
        actor_key_id: str,
        actor_role: str,
        event_type: str,
        payload_json: str,
        prev_hash: str,
    ) -> str:
        canonical = json.dumps(
            {
                "recorded_at": recorded_at,
                "thread_id": thread_id,
                "request_id": request_id,
                "actor_key_id": actor_key_id,
                "actor_role": actor_role,
                "event_type": event_type,
                "payload_json": payload_json,
                "prev_hash": prev_hash,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return hmac.new(self._hmac_key, canonical, hashlib.sha256).hexdigest()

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
        serialized = json.dumps(payload, default=str, sort_keys=True)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            latest = conn.execute(
                "SELECT event_hash FROM audit_events ORDER BY event_id DESC LIMIT 1"
            ).fetchone()
            prev_hash = str(latest["event_hash"]) if latest is not None else _GENESIS_HASH
            event_hash = self._compute_hash(
                recorded_at=now,
                thread_id=thread_id,
                request_id=request_id,
                actor_key_id=actor_key_id,
                actor_role=actor_role,
                event_type=event_type,
                payload_json=serialized,
                prev_hash=prev_hash,
            )
            cur = conn.execute(
                """
                INSERT INTO audit_events (
                    recorded_at, thread_id, request_id,
                    actor_key_id, actor_role, event_type,
                    payload_json, prev_hash, event_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    now,
                    thread_id,
                    request_id,
                    actor_key_id,
                    actor_role,
                    event_type,
                    serialized,
                    prev_hash,
                    event_hash,
                ),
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
            prev_hash=prev_hash,
            event_hash=event_hash,
        )

    def verify_integrity(self) -> bool:
        """Verify the cryptographic HMAC hash chain across the entire audit log."""
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM audit_events ORDER BY event_id ASC").fetchall()

        expected_prev = _GENESIS_HASH
        for row in rows:
            if row["prev_hash"] != expected_prev:
                return False
            recomputed = self._compute_hash(
                recorded_at=row["recorded_at"],
                thread_id=row["thread_id"],
                request_id=row["request_id"],
                actor_key_id=row["actor_key_id"],
                actor_role=row["actor_role"],
                event_type=row["event_type"],
                payload_json=row["payload_json"],
                prev_hash=row["prev_hash"],
            )
            if not hmac.compare_digest(row["event_hash"], recomputed):
                return False
            expected_prev = row["event_hash"]
        return True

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
                prev_hash=row["prev_hash"],
                event_hash=row["event_hash"],
            )
            for row in rows
        ]
