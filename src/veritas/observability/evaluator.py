from __future__ import annotations

import json
import math
import tempfile
import time
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from veritas.agent.graph import build_policy_agent_graph
from veritas.agent.llm import AgentLLM
from veritas.ingestion.chunker import load_policy_corpus
from veritas.retrieval.embedder import Embedder
from veritas.retrieval.hybrid import HybridRetriever
from veritas.retrieval.reranker import Reranker
from veritas.tools.db import PolicyDatabase


class GoldenCase(BaseModel):
    id: str
    category: Literal["policy_qa", "paraphrase_qa", "adjudication", "unanswerable"]
    query: str
    expected_chunk_ids: list[str] = Field(default_factory=list)
    expect_abstain: bool = False
    expected_payout_inr: float | None = None
    expected_hitl: bool | None = None


class RetrievalMetrics(BaseModel):
    mode: str
    cases_evaluated: int
    recall_at_1: float
    recall_at_3: float
    recall_at_5: float
    mrr: float


class CaseOutcome(BaseModel):
    id: str
    category: str
    passed: bool
    abstained: bool
    citation_grounded: bool
    citation_hit: bool | None = None
    payout_match: bool | None = None
    hitl_match: bool | None = None
    latency_ms: float
    notes: list[str] = Field(default_factory=list)


class EvalReport(BaseModel):
    embedder: str
    llm: str
    total_cases: int
    retrieval_ablation: list[RetrievalMetrics]
    citation_grounding_rate: float
    citation_hit_rate: float
    abstention_accuracy: float
    false_abstention_rate: float
    payout_exact_match_rate: float
    hitl_escalation_accuracy: float
    overall_pass_rate: float
    p50_latency_ms: float
    p95_latency_ms: float
    failures: list[CaseOutcome] = Field(default_factory=list)


def load_golden_dataset(path: Path) -> list[GoldenCase]:
    cases: list[GoldenCase] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        cases.append(GoldenCase.model_validate_json(stripped))
    return cases


def compute_recall_at_k(expected: list[str], retrieved: list[str], k: int) -> float:
    if not expected:
        return 1.0
    top_k = set(retrieved[:k])
    hits = sum(1 for cid in expected if cid in top_k)
    return hits / len(expected)


def compute_reciprocal_rank(expected: list[str], retrieved: list[str]) -> float:
    expected_set = set(expected)
    for idx, cid in enumerate(retrieved, start=1):
        if cid in expected_set:
            return 1.0 / idx
    return 0.0


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(0, min(len(ordered) - 1, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return round(ordered[rank], 2)


def evaluate_retrieval_mode(
    mode: str,
    retriever: HybridRetriever,
    cases: list[GoldenCase],
) -> RetrievalMetrics:
    qa_cases = [
        c
        for c in cases
        if c.category in ("policy_qa", "paraphrase_qa") and c.expected_chunk_ids
    ]
    r1_scores: list[float] = []
    r3_scores: list[float] = []
    r5_scores: list[float] = []
    rr_scores: list[float] = []

    for case in qa_cases:
        results = retriever.search(case.query, top_k=5)
        retrieved_ids = [r.chunk.chunk_id for r in results]
        r1_scores.append(compute_recall_at_k(case.expected_chunk_ids, retrieved_ids, 1))
        r3_scores.append(compute_recall_at_k(case.expected_chunk_ids, retrieved_ids, 3))
        r5_scores.append(compute_recall_at_k(case.expected_chunk_ids, retrieved_ids, 5))
        rr_scores.append(compute_reciprocal_rank(case.expected_chunk_ids, retrieved_ids))

    n = max(1, len(qa_cases))
    return RetrievalMetrics(
        mode=mode,
        cases_evaluated=len(qa_cases),
        recall_at_1=round(sum(r1_scores) / n, 4),
        recall_at_3=round(sum(r3_scores) / n, 4),
        recall_at_5=round(sum(r5_scores) / n, 4),
        mrr=round(sum(rr_scores) / n, 4),
    )


def run_evaluation_suite(
    dataset_path: Path,
    policies_dir: Path,
    embedder: Embedder,
    llm: AgentLLM,
    reranker: Reranker | None = None,
) -> EvalReport:
    cases = load_golden_dataset(dataset_path)
    chunks = load_policy_corpus(policies_dir)

    bm25_retriever = HybridRetriever(
        chunks=chunks, embedder=embedder, bm25_weight=1.0, dense_weight=0.0
    )
    dense_retriever = HybridRetriever(
        chunks=chunks, embedder=embedder, bm25_weight=0.0, dense_weight=1.0
    )
    hybrid_retriever = HybridRetriever(
        chunks=chunks,
        embedder=embedder,
        reranker=reranker,
        bm25_weight=1.0,
        dense_weight=1.0,
    )

    ablation = [
        evaluate_retrieval_mode("bm25_only", bm25_retriever, cases),
        evaluate_retrieval_mode("dense_only", dense_retriever, cases),
        evaluate_retrieval_mode("hybrid_rrf", hybrid_retriever, cases),
    ]

    with tempfile.TemporaryDirectory() as tmpdir:
        db = PolicyDatabase(Path(tmpdir) / "eval_claims.db")
        db.seed_sample_data()
        graph = build_policy_agent_graph(retriever=hybrid_retriever, db=db, llm=llm)

        outcomes: list[CaseOutcome] = []
        latencies: list[float] = []
        total_citations = 0
        grounded_citations = 0

        for idx, case in enumerate(cases):
            t0 = time.perf_counter()
            result: dict[str, Any] = graph.invoke(
                {"query": case.query},
                config={"configurable": {"thread_id": f"eval-{case.id}-{idx}"}},
            )
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            latencies.append(latency_ms)

            final = result["final_answer"]
            retrieved_ids = {c.chunk_id for c in result.get("retrieved_chunks", [])}
            cited_ids = [c.chunk_id for c in final.citations]

            total_citations += len(cited_ids)
            grounded_citations += sum(1 for cid in cited_ids if cid in retrieved_ids)
            all_grounded = all(cid in retrieved_ids for cid in cited_ids)

            notes: list[str] = []
            passed = True

            if final.abstained != case.expect_abstain:
                passed = False
                notes.append(f"expected abstain={case.expect_abstain}, got {final.abstained}")

            if not all_grounded:
                passed = False
                notes.append("ungrounded citation detected")

            citation_hit: bool | None = None
            if case.expected_chunk_ids and not case.expect_abstain:
                citation_hit = any(cid in cited_ids for cid in case.expected_chunk_ids)
                if case.category in ("policy_qa", "paraphrase_qa") and not citation_hit:
                    passed = False
                    notes.append(
                        f"expected citation in {case.expected_chunk_ids}, got {cited_ids}"
                    )

            payout_match: bool | None = None
            if case.expected_payout_inr is not None:
                got_payout = final.approved_payout_inr
                payout_match = (
                    got_payout is not None and abs(got_payout - case.expected_payout_inr) < 0.01
                )
                if not payout_match:
                    passed = False
                    notes.append(
                        f"expected payout={case.expected_payout_inr}, got {got_payout}"
                    )

            hitl_match: bool | None = None
            if case.expected_hitl is not None:
                got_hitl = bool(final.requires_human_approval) and (
                    result.get("__interrupt__") is not None
                )
                hitl_match = got_hitl == case.expected_hitl
                if not hitl_match:
                    passed = False
                    notes.append(f"expected hitl={case.expected_hitl}, got {got_hitl}")

            outcomes.append(
                CaseOutcome(
                    id=case.id,
                    category=case.category,
                    passed=passed,
                    abstained=final.abstained,
                    citation_grounded=all_grounded,
                    citation_hit=citation_hit,
                    payout_match=payout_match,
                    hitl_match=hitl_match,
                    latency_ms=latency_ms,
                    notes=notes,
                )
            )

    unanswerable = [o for o in outcomes if o.category == "unanswerable"]
    answerable = [o for o in outcomes if o.category != "unanswerable"]
    qa_citation_outcomes = [
        o
        for o in outcomes
        if o.category in ("policy_qa", "paraphrase_qa") and o.citation_hit is not None
    ]
    payout_outcomes = [o for o in outcomes if o.payout_match is not None]
    hitl_outcomes = [o for o in outcomes if o.hitl_match is not None]

    qa_hits = sum(1 for o in qa_citation_outcomes if o.citation_hit)

    return EvalReport(
        embedder=type(embedder).__name__,
        llm=type(llm).__name__,
        total_cases=len(outcomes),
        retrieval_ablation=ablation,
        citation_grounding_rate=round(
            grounded_citations / total_citations if total_citations else 1.0, 4
        ),
        citation_hit_rate=round(qa_hits / max(1, len(qa_citation_outcomes)), 4),
        abstention_accuracy=round(
            sum(1 for o in unanswerable if o.abstained) / max(1, len(unanswerable)), 4
        ),
        false_abstention_rate=round(
            sum(1 for o in answerable if o.abstained) / max(1, len(answerable)), 4
        ),
        payout_exact_match_rate=round(
            sum(1 for o in payout_outcomes if o.payout_match) / max(1, len(payout_outcomes)), 4
        ),
        hitl_escalation_accuracy=round(
            sum(1 for o in hitl_outcomes if o.hitl_match) / max(1, len(hitl_outcomes)), 4
        ),
        overall_pass_rate=round(
            sum(1 for o in outcomes if o.passed) / max(1, len(outcomes)), 4
        ),
        p50_latency_ms=percentile(latencies, 50.0),
        p95_latency_ms=percentile(latencies, 95.0),
        failures=[o for o in outcomes if not o.passed],
    )


def save_report(report: EvalReport, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report.model_dump(mode="json"), indent=2) + "\n",
        encoding="utf-8",
    )
