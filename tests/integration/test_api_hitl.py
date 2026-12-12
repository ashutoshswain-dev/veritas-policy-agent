from pathlib import Path

from fastapi.testclient import TestClient

from veritas.agent.llm import DeterministicRuleLLM
from veritas.api.app import create_app
from veritas.retrieval.embedder import DeterministicHashEmbedder

CLAIMANT_HEADERS = {"X-API-Key": "clk_claimant_demo_key"}
UNDERWRITER_HEADERS = {"X-API-Key": "uwk_underwriter_demo_key"}
ADMIN_HEADERS = {"X-API-Key": "adk_admin_demo_key"}


def _make_client(tmp_path: Path) -> TestClient:
    api = create_app(
        policies_dir=Path("data/policies"),
        db_path=tmp_path / "claims.db",
        checkpoint_db_path=tmp_path / "checkpoints.db",
        audit_db_path=tmp_path / "audit.db",
        embedder=DeterministicHashEmbedder(),
        llm=DeterministicRuleLLM(),
    )
    return TestClient(api)


def test_health_and_standard_policy_query(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"
        assert health.json()["chunks_indexed"] > 0

        resp = client.post(
            "/v1/query",
            headers=CLAIMANT_HEADERS,
            json={"query": "What is the ICU room rent limit in POL-204?"},
        )
        assert resp.status_code == 200
        assert "X-Request-ID" in resp.headers
        body = resp.json()
        assert body["status"] == "COMPLETED"
        assert body["final_answer"]["abstained"] is False
        assert body["final_answer"]["human_review_status"] == "NOT_REQUIRED"
        assert any(c["chunk_id"] == "POL-204::0001" for c in body["final_answer"]["citations"])


def test_hitl_interrupt_persists_across_app_restart_and_approves(tmp_path: Path) -> None:
    thread_id = "thr-hitl-approve"

    with _make_client(tmp_path) as client_before_restart:
        resp = client_before_restart.post(
            "/v1/query",
            headers=CLAIMANT_HEADERS,
            json={
                "thread_id": thread_id,
                "query": (
                    "Adjudicate hospitalization claim for MEM-1002 on 2026-06-01 for INR 250000"
                ),
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "PENDING_APPROVAL"
        assert body["interrupt_payload"]["approved_payout_inr"] == 212500.0
        assert body["final_answer"]["human_review_status"] == "PENDING"

    with _make_client(tmp_path) as client_after_restart:
        state_resp = client_after_restart.get(
            f"/v1/threads/{thread_id}",
            headers=UNDERWRITER_HEADERS,
        )
        assert state_resp.status_code == 200
        state_body = state_resp.json()
        assert state_body["status"] == "PENDING_APPROVAL"
        assert "human_review" in state_body["next_nodes"]

        approve_resp = client_after_restart.post(
            f"/v1/threads/{thread_id}/approve",
            headers={**UNDERWRITER_HEADERS, "Idempotency-Key": "idem-approve-1"},
            json={
                "approved": True,
                "reviewer": "Senior Underwriter A",
                "notes": "Discharge summary and itemized bill verified.",
            },
        )
        assert approve_resp.status_code == 200
        done = approve_resp.json()
        assert done["status"] == "COMPLETED"
        assert done["trace"][-1] == "human_review"
        assert done["final_answer"]["approved_payout_inr"] == 212500.0
        assert done["final_answer"]["human_review_status"] == "APPROVED"
        assert done["final_answer"]["reviewer"] == "Senior Underwriter A"

        # Same Idempotency-Key safely replays prior approval response
        idempotent_replay = client_after_restart.post(
            f"/v1/threads/{thread_id}/approve",
            headers={**UNDERWRITER_HEADERS, "Idempotency-Key": "idem-approve-1"},
            json={
                "approved": True,
                "reviewer": "Senior Underwriter A",
                "notes": "Discharge summary and itemized bill verified.",
            },
        )
        assert idempotent_replay.status_code == 200
        assert idempotent_replay.json()["final_answer"]["approved_payout_inr"] == 212500.0

        # New approval attempt without matching key returns 409 Conflict
        duplicate = client_after_restart.post(
            f"/v1/threads/{thread_id}/approve",
            headers=UNDERWRITER_HEADERS,
            json={"approved": True, "reviewer": "Underwriter B"},
        )
        assert duplicate.status_code == 409

        audit_resp = client_after_restart.get(
            f"/v1/audit/{thread_id}",
            headers=ADMIN_HEADERS,
        )
        assert audit_resp.status_code == 200
        event_types = [e["event_type"] for e in audit_resp.json()["events"]]
        assert event_types == ["QUERY_ADJUDICATED", "HUMAN_REVIEW_DECIDED"]


def test_hitl_rejection_zeros_out_approved_payout(tmp_path: Path) -> None:
    thread_id = "thr-hitl-reject"
    with _make_client(tmp_path) as client:
        paused = client.post(
            "/v1/query",
            headers=CLAIMANT_HEADERS,
            json={
                "thread_id": thread_id,
                "query": (
                    "Adjudicate hospitalization claim for MEM-1002 on 2026-06-01 for INR 250000"
                ),
            },
        )
        assert paused.json()["status"] == "PENDING_APPROVAL"

        rejected = client.post(
            f"/v1/threads/{thread_id}/approve",
            headers=UNDERWRITER_HEADERS,
            json={
                "approved": False,
                "reviewer": "Senior Underwriter B",
                "notes": "Hospital invoices missing physician signature.",
            },
        )
        assert rejected.status_code == 200
        body = rejected.json()
        assert body["final_answer"]["human_review_status"] == "REJECTED"
        assert body["final_answer"]["approved_payout_inr"] == 0.0


def test_sse_stream_emits_node_and_interrupt_events(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        with client.stream(
            "POST",
            "/v1/query/stream",
            headers=CLAIMANT_HEADERS,
            json={
                "thread_id": "thr-sse-1",
                "query": (
                    "Adjudicate hospitalization claim for MEM-1002 on 2026-06-01 for INR 250000"
                ),
            },
        ) as response:
            assert response.status_code == 200
            raw_stream = "".join(response.iter_text())

        assert "event: start" in raw_stream
        assert "event: node" in raw_stream
        assert "event: interrupt" in raw_stream
        assert "event: final" in raw_stream
        assert "PENDING_APPROVAL" in raw_stream
