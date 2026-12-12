from pathlib import Path

import pytest

from veritas.agent.llm import DeterministicRuleLLM
from veritas.observability.evaluator import (
    compute_recall_at_k,
    compute_reciprocal_rank,
    load_golden_dataset,
    run_evaluation_suite,
)
from veritas.retrieval.embedder import DeterministicHashEmbedder


def test_recall_and_mrr_math() -> None:
    assert compute_recall_at_k(["A", "B"], ["A", "C", "B"], k=1) == pytest.approx(0.5)
    assert compute_recall_at_k(["A", "B"], ["A", "C", "B"], k=3) == pytest.approx(1.0)
    assert compute_reciprocal_rank(["B"], ["A", "C", "B"]) == pytest.approx(1.0 / 3.0)
    assert compute_reciprocal_rank(["Z"], ["A", "C", "B"]) == 0.0


def test_golden_dataset_has_30_plus_cases_across_all_categories() -> None:
    cases = load_golden_dataset(Path("evals/golden_dataset.jsonl"))
    assert len(cases) >= 32
    categories = {c.category for c in cases}
    assert categories == {"policy_qa", "paraphrase_qa", "adjudication", "unanswerable"}


def test_deterministic_eval_suite_meets_all_quality_gates() -> None:
    report = run_evaluation_suite(
        dataset_path=Path("evals/golden_dataset.jsonl"),
        policies_dir=Path("data/policies"),
        embedder=DeterministicHashEmbedder(),
        llm=DeterministicRuleLLM(),
    )
    assert report.citation_grounding_rate == 1.0
    assert report.abstention_accuracy >= 0.90
    assert report.payout_exact_match_rate == 1.0
    assert report.hitl_escalation_accuracy == 1.0
    assert report.overall_pass_rate >= 0.90
