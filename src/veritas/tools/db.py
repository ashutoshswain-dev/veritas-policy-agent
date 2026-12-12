from __future__ import annotations

import json
import sqlite3
from datetime import date
from pathlib import Path

from veritas.tools.models import ClaimHistoryRecord, MemberPolicyRecord

DEFAULT_DB_PATH = Path("data/claims.db")


class PolicyDatabase:
    """Read-focused SQLite repository for member policies and historical claims."""

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS member_policies (
                    member_id TEXT PRIMARY KEY,
                    full_name TEXT NOT NULL,
                    age_at_inception INTEGER NOT NULL,
                    policy_code TEXT NOT NULL,
                    policy_status TEXT NOT NULL,
                    start_date TEXT NOT NULL,
                    end_date TEXT NOT NULL,
                    annual_sum_insured_inr REAL NOT NULL,
                    deductible_used_inr REAL NOT NULL,
                    ytd_claimed_inr REAL NOT NULL,
                    declared_peds_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS claim_history (
                    claim_id TEXT PRIMARY KEY,
                    member_id TEXT NOT NULL,
                    policy_code TEXT NOT NULL,
                    claim_date TEXT NOT NULL,
                    claim_type TEXT NOT NULL,
                    claimed_amount_inr REAL NOT NULL,
                    approved_amount_inr REAL NOT NULL,
                    status TEXT NOT NULL,
                    FOREIGN KEY (member_id) REFERENCES member_policies(member_id)
                );
                """
            )

    def seed_sample_data(self) -> None:
        members = [
            (
                "MEM-1001",
                "Aarav Sharma",
                34,
                "POL-204",
                "ACTIVE",
                "2025-01-01",
                "2027-01-01",
                500000.0,
                0.0,
                0.0,
                json.dumps(["Type 2 Diabetes"]),
            ),
            (
                "MEM-1002",
                "Meera Nair",
                64,
                "POL-204",
                "ACTIVE",
                "2024-06-01",
                "2027-06-01",
                500000.0,
                10000.0,
                120000.0,
                json.dumps(["Hypertension"]),
            ),
            (
                "MEM-1003",
                "Rohan Verma",
                29,
                "POL-204",
                "ACTIVE",
                "2026-11-25",
                "2027-11-25",
                500000.0,
                0.0,
                0.0,
                json.dumps([]),
            ),
            (
                "MEM-1004",
                "Priya Sen",
                31,
                "POL-309",
                "ACTIVE",
                "2026-01-01",
                "2026-12-31",
                2500000.0,
                0.0,
                0.0,
                json.dumps([]),
            ),
            (
                "MEM-1005",
                "Vikram Das",
                45,
                "POL-204",
                "EXPIRED",
                "2024-01-01",
                "2025-12-31",
                500000.0,
                0.0,
                0.0,
                json.dumps([]),
            ),
        ]

        claims = [
            (
                "CLM-9001",
                "MEM-1002",
                "POL-204",
                "2026-02-14",
                "hospitalization",
                151176.47,
                120000.0,
                "SETTLED",
            ),
            (
                "CLM-9002",
                "MEM-1001",
                "POL-204",
                "2025-09-10",
                "hospitalization",
                18000.0,
                0.0,
                "DENIED_EXCLUSION",
            ),
        ]

        with self._connect() as conn:
            conn.executemany(
                """
                INSERT OR REPLACE INTO member_policies VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )
                """,
                members,
            )
            conn.executemany(
                """
                INSERT OR REPLACE INTO claim_history VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?
                )
                """,
                claims,
            )

    def get_member_policy(self, member_id: str) -> MemberPolicyRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM member_policies WHERE member_id = ?",
                (member_id.strip().upper(),),
            ).fetchone()

        if row is None:
            return None

        return MemberPolicyRecord(
            member_id=row["member_id"],
            full_name=row["full_name"],
            age_at_inception=row["age_at_inception"],
            policy_code=row["policy_code"],
            policy_status=row["policy_status"],
            start_date=date.fromisoformat(row["start_date"]),
            end_date=date.fromisoformat(row["end_date"]),
            annual_sum_insured_inr=row["annual_sum_insured_inr"],
            deductible_used_inr=row["deductible_used_inr"],
            ytd_claimed_inr=row["ytd_claimed_inr"],
            declared_peds=json.loads(row["declared_peds_json"]),
        )

    def get_claim_history(self, member_id: str) -> list[ClaimHistoryRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM claim_history
                WHERE member_id = ?
                ORDER BY claim_date DESC
                """,
                (member_id.strip().upper(),),
            ).fetchall()

        return [
            ClaimHistoryRecord(
                claim_id=row["claim_id"],
                member_id=row["member_id"],
                policy_code=row["policy_code"],
                claim_date=date.fromisoformat(row["claim_date"]),
                claim_type=row["claim_type"],
                claimed_amount_inr=row["claimed_amount_inr"],
                approved_amount_inr=row["approved_amount_inr"],
                status=row["status"],
            )
            for row in rows
        ]
