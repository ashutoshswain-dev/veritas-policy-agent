import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi.testclient import TestClient

from veritas.agent.llm import DeterministicRuleLLM
from veritas.api.app import create_app
from veritas.observability.audit import AuditLedger
from veritas.retrieval.embedder import DeterministicHashEmbedder

CLAIMANT_HEADERS = {"X-API-Key": "clk_claimant_demo_key"}
UNDERWRITER_HEADERS = {"X-API-Key": "uwk_underwriter_demo_key"}


def test_audit_ledger_hmac_chain_detects_tampering_and_deletion(tmp_path: Path) -> None:
    db_file = tmp_path / "audit.db"
    ledger = AuditLedger(db_file, hmac_secret="test-audit-secret")

    e1 = ledger.append_event(
        thread_id="thr-1",
        request_id="req-1",
        actor_key_id="clk",
        actor_role="claimant",
        event_type="QUERY_ADJUDICATED",
        payload={"approved_payout_inr": 250000.0},
    )
    e2 = ledger.append_event(
        thread_id="thr-1",
        request_id="req-2",
        actor_key_id="uwk",
        actor_role="underwriter",
        event_type="HUMAN_REVIEW_DECIDED",
        payload={"approved": True, "approved_payout_inr": 250000.0},
    )
    e3 = ledger.append_event(
        thread_id="thr-2",
        request_id="req-3",
        actor_key_id="adk",
        actor_role="admin",
        event_type="POLICY_INGESTED",
        payload={"doc_id": "POL-999"},
    )

    assert e1.prev_hash == "GENESIS"
    assert e2.prev_hash == e1.event_hash
    assert e3.prev_hash == e2.event_hash
    assert ledger.verify_integrity() is True

    # Out-of-band payload mutation must break the HMAC chain
    with sqlite3.connect(db_file) as conn:
        conn.execute(
            "UPDATE audit_events SET payload_json = ? WHERE event_id = 1",
            ('{"approved_payout_inr": 999999.0}',),
        )
    assert ledger.verify_integrity() is False


def test_audit_ledger_detects_middle_row_deletion(tmp_path: Path) -> None:
    db_file = tmp_path / "audit_del.db"
    ledger = AuditLedger(db_file, hmac_secret="test-audit-secret")

    for i in range(3):
        ledger.append_event(
            thread_id=f"thr-{i}",
            request_id=f"req-{i}",
            actor_key_id="uwk",
            actor_role="underwriter",
            event_type="EVENT",
            payload={"step": i},
        )
    assert ledger.verify_integrity() is True

    with sqlite3.connect(db_file) as conn:
        conn.execute("DELETE FROM audit_events WHERE event_id = 2")
    assert ledger.verify_integrity() is False


def test_concurrent_approval_requests_serialize_cleanly(tmp_path: Path) -> None:
    api = create_app(
        policies_dir=Path("data/policies"),
        db_path=tmp_path / "claims.db",
        checkpoint_db_path=tmp_path / "checkpoints.db",
        embedder=DeterministicHashEmbedder(),
        llm=DeterministicRuleLLM(),
    )

    with TestClient(api) as client:
        q_resp = client.post(
            "/v1/query",
            headers=CLAIMANT_HEADERS,
            json={
                "query": (
                    "Adjudicate hospitalization claim for MEM-1001 on 2026-06-15 "
                    "for INR 220000 with 2 room days at INR 5000/day"
                )
            },
        )
        assert q_resp.status_code == 200
        assert q_resp.json()["status"] == "PENDING_APPROVAL"
        thread_id = q_resp.json()["thread_id"]

        def submit_approve(reviewer: str) -> int:
            resp = client.post(
                f"/v1/threads/{thread_id}/approve",
                headers=UNDERWRITER_HEADERS,
                json={"approved": True, "reviewer": reviewer, "notes": "Verified"},
            )
            return resp.status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(submit_approve, ["Underwriter-A", "Underwriter-B"]))

        assert sorted(statuses) == [200, 409]
