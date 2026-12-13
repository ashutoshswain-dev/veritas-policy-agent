from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from tests.unit.test_compare_and_claim_parser import _build_multiline_pdf
from veritas.agent.llm import DeterministicRuleLLM
from veritas.api.app import create_app
from veritas.retrieval.embedder import DeterministicHashEmbedder

CLAIMANT_HEADERS = {"X-API-Key": "clk_claimant_demo_key"}
UNDERWRITER_HEADERS = {"X-API-Key": "uwk_underwriter_demo_key"}


def test_healthz_and_critic_findings_in_pdf_and_dossier(tmp_path: Path) -> None:
    api = create_app(
        policies_dir=Path("data/policies"),
        db_path=tmp_path / "claims.db",
        checkpoint_db_path=tmp_path / "checkpoints.db",
        audit_db_path=tmp_path / "audit.db",
        vector_db_path=tmp_path / "vectors.db",
        embedder=DeterministicHashEmbedder(),
        llm=DeterministicRuleLLM(),
    )

    # Duplicate line item + excluded cosmetic procedure triggers BLOCKER critic findings
    # even though total billed amount (INR 30,000) is below INR 150,000.
    anomalous_pdf = _build_multiline_pdf(
        [
            "SUNRISE CLINIC INVOICE",
            "Member ID: MEM-1001",
            "Policy Code: POL-204",
            "Admission Date: 2026-06-15",
            "Cosmetic Dental Implant: INR 15,000",
            "Cosmetic Dental Implant: INR 15,000",
            "Total Billed Amount: INR 30,000",
        ]
    )

    with TestClient(api) as client:
        hz = client.get("/healthz")
        assert hz.status_code == 200
        assert hz.json()["status"] == "ok"

        adj = client.post(
            "/v1/claims/adjudicate/pdf",
            headers=CLAIMANT_HEADERS,
            files={"file": ("anomalous.pdf", anomalous_pdf, "application/pdf")},
        )
        assert adj.status_code == 200
        body = adj.json()
        assert body["status"] == "PENDING_APPROVAL"
        assert body["deduction_ledger"]["requires_human_approval"] is True
        rule_codes = {f["rule_code"] for f in body["critic_findings"]}
        assert "CRITIC-DUP-LINE-ITEM" in rule_codes
        assert "CRITIC-EXCLUSION-CLAUSE" in rule_codes

        dossier = client.get(
            f"/v1/threads/{body['thread_id']}/dossier",
            headers=UNDERWRITER_HEADERS,
        )
        assert dossier.status_code == 200
        assert "Critic Findings" in dossier.text
        assert "CRITIC-DUP-LINE-ITEM" in dossier.text
        assert "CRITIC-EXCLUSION-CLAUSE" in dossier.text
