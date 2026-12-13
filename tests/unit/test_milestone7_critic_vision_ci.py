from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from tests.unit.test_compare_and_claim_parser import _build_multiline_pdf
from veritas.agent.graph import build_policy_agent_graph
from veritas.agent.llm import DeterministicRuleLLM
from veritas.ingestion.chunker import extract_pdf_bytes, load_policy_corpus
from veritas.ingestion.claim_parser import parse_claim_bill_pdf_bytes
from veritas.retrieval.embedder import DeterministicHashEmbedder
from veritas.retrieval.hybrid import HybridRetriever
from veritas.tools.db import PolicyDatabase


def test_exclusion_critic_escalates_blocker_below_150k_to_hitl(tmp_path: Path) -> None:
    chunks = load_policy_corpus(Path("data/policies"))
    retriever = HybridRetriever(chunks=chunks, embedder=DeterministicHashEmbedder())
    db = PolicyDatabase(tmp_path / "claims.db")
    db.seed_sample_data()
    graph = build_policy_agent_graph(
        retriever=retriever,
        db=db,
        llm=DeterministicRuleLLM(),
    )

    # MEM-1001 is eligible (INR 40,000 - 10,000 deductible = INR 30,000 < INR 150,000),
    # yet the BLOCKER finding (non-payable exclusion) must escalate to HITL review.
    result = graph.invoke(
        {
            "query": (
                "Adjudicate hospitalization claim for MEM-1001 on 2026-06-15 "
                "for INR 40000 including non-payable consumables"
            )
        },
        config={"configurable": {"thread_id": "critic-wait-blocker-1"}},
    )
    assert "exclusion_critic" in result["trace"]
    final = result["final_answer"]
    assert final is not None
    assert final.approved_payout_inr == 30000.0
    assert final.requires_human_approval is True
    assert final.human_review_status == "PENDING"
    assert any(
        f.severity == "BLOCKER" and f.rule_code == "CRITIC-EXCLUSION-CLAUSE"
        for f in final.critic_findings
    )
    assert "Critic Findings" in final.answer


def test_exclusion_critic_flags_accident_waiver_as_info(tmp_path: Path) -> None:
    chunks = load_policy_corpus(Path("data/policies"))
    retriever = HybridRetriever(chunks=chunks, embedder=DeterministicHashEmbedder())
    db = PolicyDatabase(tmp_path / "claims.db")
    db.seed_sample_data()
    graph = build_policy_agent_graph(
        retriever=retriever,
        db=db,
        llm=DeterministicRuleLLM(),
    )

    result = graph.invoke(
        {
            "query": (
                "Adjudicate emergency accident hospitalization claim for MEM-1003 "
                "on 2026-12-05 for INR 40000"
            )
        },
        config={"configurable": {"thread_id": "critic-accident-info-1"}},
    )
    final = result["final_answer"]
    assert final is not None
    assert final.requires_human_approval is False
    assert any(
        f.severity == "INFO" and f.rule_code == "CRITIC-ACCIDENT-WAIVER"
        for f in final.critic_findings
    )


def test_scanned_pdf_vision_fallback_offline_error_and_mocked_vision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Build a valid PDF with empty text stream (simulating scanned/image-only PDF)
    empty_text_pdf = _build_multiline_pdf([""])

    # Offline without GEMINI_API_KEY raises clear actionable ValueError
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(ValueError, match="Configure GEMINI_API_KEY"):
        extract_pdf_bytes(empty_text_pdf)

    # With GEMINI_API_KEY configured, triggers page rendering + Gemini vision extraction
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-key")
    vision_bill = "\n".join(
        [
            "Member ID: MEM-1001",
            "Policy Code: POL-204",
            "Admission Date: 2026-06-15",
            "Room Category: Standard",
            "Room Days: 2",
            "Room Rate/Day: INR 6,000",
            "Room Charges: INR 12,000",
            "Total Billed Amount: INR 52,000",
        ]
    )
    with (
        patch(
            "veritas.ingestion.chunker.render_pdf_pages_to_png",
            return_value=[b"\x89PNG\r\n\x1a\nfake"],
        ) as mock_render,
        patch(
            "veritas.ingestion.chunker.extract_text_via_gemini_vision",
            return_value=vision_bill,
        ) as mock_vision,
    ):
        parsed = parse_claim_bill_pdf_bytes(empty_text_pdf)
        assert mock_render.called
        assert mock_vision.called
        assert parsed.member_id == "MEM-1001"
        assert parsed.total_billed_inr == 52000.0
        assert parsed.room_days == 2


def test_production_container_and_ci_files_exist_and_are_valid() -> None:
    dockerfile = Path("Dockerfile").read_text(encoding="utf-8")
    assert "FROM python:3.12-slim" in dockerfile
    assert "USER veritas" in dockerfile
    assert "/healthz" in dockerfile
    assert "uvicorn" in dockerfile

    compose = Path("docker-compose.yml").read_text(encoding="utf-8")
    assert "8000:8000" in compose
    assert "veritas_state.db" in compose
    assert "veritas_vectors.db" in compose
    assert "veritas_audit.db" in compose
    assert "GEMINI_API_KEY" in compose
    assert "VERITAS_EMBEDDER" in compose

    ci = Path(".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "ruff check src tests evals" in ci
    assert "pytest -v" in ci
    assert "python evals/run_eval.py --embedder hash --llm rule --gate" in ci
