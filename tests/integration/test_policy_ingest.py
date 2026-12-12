from pathlib import Path

from fastapi.testclient import TestClient

from veritas.agent.llm import DeterministicRuleLLM
from veritas.api.app import create_app
from veritas.retrieval.embedder import DeterministicHashEmbedder

CLAIMANT_HEADERS = {"X-API-Key": "clk_claimant_demo_key"}
ADMIN_HEADERS = {"X-API-Key": "adk_admin_demo_key"}


def test_admin_ingest_deduplicates_and_updates_live_search(tmp_path: Path) -> None:
    policies_copy = tmp_path / "policies"
    policies_copy.mkdir()
    for src_md in Path("data/policies").glob("*.md"):
        (policies_copy / src_md.name).write_text(src_md.read_text(encoding="utf-8"))

    api = create_app(
        policies_dir=policies_copy,
        db_path=tmp_path / "claims.db",
        checkpoint_db_path=tmp_path / "checkpoints.db",
        embedder=DeterministicHashEmbedder(),
        llm=DeterministicRuleLLM(),
    )

    payload = {
        "doc_id": "POL-410",
        "title": "Veritas Cyber & Data Breach Shield",
        "category": "cyber_insurance",
        "effective_date": "2026-01-01",
        "body_markdown": (
            "# Section 1: Incident Response\n"
            "## 1.1 Ransomware Forensic Limit\n"
            "POL-410 reimburses digital forensics up to INR 750000 after ransomware."
        ),
    }

    with TestClient(api) as client:
        # Non-admin cannot ingest
        forbidden = client.post("/v1/policies/ingest", headers=CLAIMANT_HEADERS, json=payload)
        assert forbidden.status_code == 403

        first = client.post("/v1/policies/ingest", headers=ADMIN_HEADERS, json=payload)
        assert first.status_code == 200
        assert first.json()["deduplicated"] is False
        assert first.json()["chunks_added"] == 1

        # Identical payload is deduplicated via SHA-256
        second = client.post("/v1/policies/ingest", headers=ADMIN_HEADERS, json=payload)
        assert second.status_code == 200
        assert second.json()["deduplicated"] is True
        assert second.json()["chunks_added"] == 0

        # Newly ingested policy is immediately searchable via /v1/query
        q_resp = client.post(
            "/v1/query",
            headers=CLAIMANT_HEADERS,
            json={"query": "What is the ransomware forensic limit in POL-410?"},
        )
        assert q_resp.status_code == 200
        citations = [c["doc_id"] for c in q_resp.json()["final_answer"]["citations"]]
        assert "POL-410" in citations
