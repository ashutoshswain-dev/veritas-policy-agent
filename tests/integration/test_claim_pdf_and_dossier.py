from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from tests.unit.test_compare_and_claim_parser import _build_multiline_pdf
from veritas.agent.llm import DeterministicRuleLLM
from veritas.api.app import create_app
from veritas.retrieval.embedder import DeterministicHashEmbedder

CLAIMANT_HEADERS = {"X-API-Key": "clk_claimant_demo_key"}
UNDERWRITER_HEADERS = {"X-API-Key": "uwk_underwriter_demo_key"}
ADMIN_HEADERS = {"X-API-Key": "adk_admin_demo_key"}


def test_claim_pdf_adjudication_and_dossier_export_with_rbac_and_hmac(tmp_path: Path) -> None:
    api = create_app(
        policies_dir=Path("data/policies"),
        db_path=tmp_path / "claims.db",
        checkpoint_db_path=tmp_path / "checkpoints.db",
        audit_db_path=tmp_path / "audit.db",
        vector_db_path=tmp_path / "vectors.db",
        embedder=DeterministicHashEmbedder(),
        llm=DeterministicRuleLLM(),
    )

    bill_pdf = _build_multiline_pdf(
        [
            "CITY CARE HOSPITAL INVOICE",
            "Member ID: MEM-1002",
            "Policy Code: POL-204",
            "Admission Date: 2026-07-01",
            "Room Category: ICU",
            "Room Days: 5",
            "Room Rate/Day: INR 12,000",
            "ICU Room Charges: INR 60,000",
            "Cardiac Procedure: INR 160,000",
            "Total Billed Amount: INR 220,000",
        ]
    )

    with TestClient(api) as client:
        # Reject non-PDF upload
        bad_resp = client.post(
            "/v1/claims/adjudicate/pdf",
            headers=CLAIMANT_HEADERS,
            files={"file": ("bill.txt", b"not a pdf", "text/plain")},
        )
        assert bad_resp.status_code == 400

        # Adjudicate valid claim bill PDF
        adj_resp = client.post(
            "/v1/claims/adjudicate/pdf",
            headers=CLAIMANT_HEADERS,
            files={"file": ("invoice.pdf", bill_pdf, "application/pdf")},
        )
        assert adj_resp.status_code == 200
        body = adj_resp.json()
        thread_id = body["thread_id"]
        assert body["member_id"] == "MEM-1002"
        assert body["policy_code"] == "POL-204"
        # MEM-1002: ICU cap = 2% of 500k = 10,000/day -> 5*(12k-10k) = 10,000 disallowed
        # Deductible already used (10,000); 210,000 * 15% copay = 31,500 -> Net = 178,500 (HITL)
        ledger = body["deduction_ledger"]
        assert ledger["claimed_amount_inr"] == 220000.0
        assert ledger["room_rent_disallowed_inr"] == 10000.0
        assert ledger["copay_applied_inr"] == 31500.0
        assert ledger["approved_payout_inr"] == 178500.0
        assert ledger["requires_human_approval"] is True
        assert body["status"] == "PENDING_APPROVAL"
        assert len(body["cited_sections"]) >= 1

        # RBAC on dossier export: unauthenticated -> 401, claimant -> 403
        unauth_dossier = client.get(f"/v1/threads/{thread_id}/dossier")
        assert unauth_dossier.status_code == 401

        claimant_dossier = client.get(
            f"/v1/threads/{thread_id}/dossier",
            headers=CLAIMANT_HEADERS,
        )
        assert claimant_dossier.status_code == 403

        # Underwriter can export Markdown and HTML dossier with HMAC event_hash
        audit_resp = client.get(f"/v1/audit/{thread_id}", headers=ADMIN_HEADERS)
        assert audit_resp.status_code == 200
        latest_hash = audit_resp.json()["events"][-1]["event_hash"]
        assert len(latest_hash) == 64

        md_dossier = client.get(
            f"/v1/threads/{thread_id}/dossier?format=markdown",
            headers=UNDERWRITER_HEADERS,
        )
        assert md_dossier.status_code == 200
        assert "attachment; filename=" in md_dossier.headers.get("content-disposition", "")
        assert "INR 178,500.00" in md_dossier.text
        assert latest_hash in md_dossier.text

        html_dossier = client.get(
            f"/v1/threads/{thread_id}/dossier?format=html",
            headers=UNDERWRITER_HEADERS,
        )
        assert html_dossier.status_code == 200
        assert "<html" in html_dossier.text.lower()
        assert latest_hash in html_dossier.text


def test_hitl_approved_query_dossier_includes_reviewer_and_hmac(tmp_path: Path) -> None:
    api = create_app(
        policies_dir=Path("data/policies"),
        db_path=tmp_path / "claims.db",
        checkpoint_db_path=tmp_path / "checkpoints.db",
        audit_db_path=tmp_path / "audit.db",
        vector_db_path=tmp_path / "vectors.db",
        embedder=DeterministicHashEmbedder(),
        llm=DeterministicRuleLLM(),
    )

    with TestClient(api) as client:
        q_resp = client.post(
            "/v1/query",
            headers=CLAIMANT_HEADERS,
            json={
                "query": (
                    "Adjudicate hospitalization claim for MEM-1001 on 2026-06-01 for INR 200000"
                )
            },
        )
        assert q_resp.status_code == 200
        thread_id = q_resp.json()["thread_id"]
        assert q_resp.json()["status"] == "PENDING_APPROVAL"

        app_resp = client.post(
            f"/v1/threads/{thread_id}/approve",
            headers=UNDERWRITER_HEADERS,
            json={"approved": True, "reviewer": "Dr. Rao", "notes": "Verified discharge summary"},
        )
        assert app_resp.status_code == 200

        audit_resp = client.get(f"/v1/audit/{thread_id}", headers=ADMIN_HEADERS)
        latest_hash = audit_resp.json()["events"][-1]["event_hash"]

        dossier = client.get(
            f"/v1/threads/{thread_id}/dossier",
            headers=UNDERWRITER_HEADERS,
        )
        assert dossier.status_code == 200
        assert "APPROVED" in dossier.text
        assert "Dr. Rao" in dossier.text
        assert "Verified discharge summary" in dossier.text
        assert latest_hash in dossier.text
