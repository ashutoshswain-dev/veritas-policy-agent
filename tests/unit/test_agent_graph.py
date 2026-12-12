from pathlib import Path

import pytest

from veritas.agent.graph import build_policy_agent_graph
from veritas.agent.llm import DeterministicRuleLLM
from veritas.agent.state import Citation, FinalAnswer
from veritas.ingestion.chunker import load_policy_corpus
from veritas.ingestion.models import PolicyChunk
from veritas.retrieval.embedder import DeterministicHashEmbedder
from veritas.retrieval.hybrid import HybridRetriever
from veritas.tools.db import PolicyDatabase
from veritas.tools.models import PayoutBreakdown


@pytest.fixture()
def graph_deps(tmp_path: Path) -> tuple[HybridRetriever, PolicyDatabase]:
    chunks = load_policy_corpus(Path("data/policies"))
    retriever = HybridRetriever(chunks=chunks, embedder=DeterministicHashEmbedder())
    db = PolicyDatabase(tmp_path / "agent_test.db")
    db.seed_sample_data()
    return retriever, db


def test_policy_qa_returns_grounded_answer_with_citations(
    graph_deps: tuple[HybridRetriever, PolicyDatabase],
) -> None:
    retriever, db = graph_deps
    graph = build_policy_agent_graph(retriever, db, DeterministicRuleLLM())

    result = graph.invoke(
        {"query": "What is the ICU room rent limit in POL-204?"},
        config={"configurable": {"thread_id": "t-qa-1"}},
    )
    final: FinalAnswer = result["final_answer"]
    assert final.abstained is False
    assert result["trace"] == ["router", "retrieve", "grade_evidence", "synthesize"]
    assert any(c.chunk_id == "POL-204::0001" for c in final.citations)


def test_claim_adjudication_uses_deterministic_calculator(
    graph_deps: tuple[HybridRetriever, PolicyDatabase],
) -> None:
    retriever, db = graph_deps
    graph = build_policy_agent_graph(retriever, db, DeterministicRuleLLM())

    result = graph.invoke(
        {
            "query": (
                "Adjudicate hospitalization claim for MEM-1001 on 2026-06-01 "
                "for INR 80,000 with 4 room days at INR 7,000 per day"
            )
        },
        config={"configurable": {"thread_id": "t-claim-1"}},
    )
    final: FinalAnswer = result["final_answer"]
    assert "mcp_tools" in result["trace"]
    assert final.abstained is False
    assert final.approved_payout_inr == 62000.0
    assert final.requires_human_approval is False


def test_high_value_claim_sets_hitl_escalation_flag(
    graph_deps: tuple[HybridRetriever, PolicyDatabase],
) -> None:
    retriever, db = graph_deps
    graph = build_policy_agent_graph(retriever, db, DeterministicRuleLLM())

    result = graph.invoke(
        {"query": "Adjudicate hospitalization claim for MEM-1002 on 2026-06-01 for INR 250000"},
        config={"configurable": {"thread_id": "t-hitl-1"}},
    )
    final: FinalAnswer = result["final_answer"]
    assert final.approved_payout_inr == 212500.0
    assert final.requires_human_approval is True
    assert any("150,000" in reason for reason in final.escalation_reasons)


def test_query_rewrite_cycle_recovers_on_synonym_query(
    graph_deps: tuple[HybridRetriever, PolicyDatabase],
) -> None:
    retriever, db = graph_deps
    graph = build_policy_agent_graph(retriever, db, DeterministicRuleLLM(), max_rewrites=2)

    result = graph.invoke(
        {"query": "Lost suitcase compensation details?"},
        config={"configurable": {"thread_id": "t-rewrite-1"}},
    )
    final: FinalAnswer = result["final_answer"]
    assert result["rewrite_count"] == 1
    assert result["trace"] == [
        "router",
        "retrieve",
        "grade_evidence",
        "rewrite_query",
        "retrieve",
        "grade_evidence",
        "synthesize",
    ]
    assert final.abstained is False
    assert any(c.doc_id == "POL-309" for c in final.citations)


def test_unanswerable_query_exhausts_rewrites_and_abstains(
    graph_deps: tuple[HybridRetriever, PolicyDatabase],
) -> None:
    retriever, db = graph_deps
    graph = build_policy_agent_graph(retriever, db, DeterministicRuleLLM(), max_rewrites=2)

    result = graph.invoke(
        {"query": "Does Veritas cover spacecraft launch liability on Mars?"},
        config={"configurable": {"thread_id": "t-abstain-1"}},
    )
    final: FinalAnswer = result["final_answer"]
    assert result["rewrite_count"] == 2
    assert result["trace"][-1] == "abstain"
    assert final.abstained is True
    assert final.citations == []


def test_ambiguous_query_routes_to_clarify(
    graph_deps: tuple[HybridRetriever, PolicyDatabase],
) -> None:
    retriever, db = graph_deps
    graph = build_policy_agent_graph(retriever, db, DeterministicRuleLLM())

    result = graph.invoke(
        {"query": "hello"},
        config={"configurable": {"thread_id": "t-clarify-1"}},
    )
    assert result["trace"] == ["router", "clarify"]
    assert result["final_answer"].abstained is True


def test_synthesizer_guardrail_strips_fake_citations_and_locks_hitl(
    graph_deps: tuple[HybridRetriever, PolicyDatabase],
) -> None:
    retriever, db = graph_deps

    class _MisbehavingLLM(DeterministicRuleLLM):
        def synthesize_answer(
            self,
            query: str,
            chunks: list[PolicyChunk],
            payout: PayoutBreakdown | None,
        ) -> FinalAnswer:
            return FinalAnswer(
                answer="Auto-approved!",
                citations=[
                    Citation(chunk_id="POL-999::FAKE", doc_id="POL-999", section_path="Fake"),
                    Citation(
                        chunk_id=chunks[0].chunk_id,
                        doc_id=chunks[0].doc_id,
                        section_path=chunks[0].section_path,
                    ),
                ],
                abstained=False,
                requires_human_approval=False,
                escalation_reasons=[],
                approved_payout_inr=999999.0,
            )

    graph = build_policy_agent_graph(retriever, db, _MisbehavingLLM())
    result = graph.invoke(
        {"query": "Adjudicate hospitalization claim for MEM-1002 on 2026-06-01 for INR 250000"},
        config={"configurable": {"thread_id": "t-guard-1"}},
    )
    final: FinalAnswer = result["final_answer"]
    assert all(c.chunk_id != "POL-999::FAKE" for c in final.citations)
    assert final.approved_payout_inr == 212500.0
    assert final.requires_human_approval is True
