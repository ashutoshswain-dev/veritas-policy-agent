from __future__ import annotations

import argparse
import sys
from pathlib import Path

from veritas.agent.llm import AgentLLM, DeterministicRuleLLM, GeminiAgentLLM
from veritas.observability.evaluator import (
    EvalReport,
    run_evaluation_suite,
    save_report,
)
from veritas.retrieval.embedder import (
    DeterministicHashEmbedder,
    Embedder,
    LocalSentenceEmbedder,
)
from veritas.retrieval.reranker import (
    CrossEncoderReranker,
    LexicalOverlapReranker,
    Reranker,
)


def _select_embedder(name: str) -> Embedder:
    if name == "local":
        return LocalSentenceEmbedder()
    return DeterministicHashEmbedder()


def _select_reranker(name: str) -> Reranker:
    if name == "cross_encoder":
        return CrossEncoderReranker()
    return LexicalOverlapReranker()


def _select_llm(name: str) -> AgentLLM:
    if name == "gemini":
        return GeminiAgentLLM()
    return DeterministicRuleLLM()


def _print_summary(report: EvalReport) -> None:
    print(f"\n=== VERITAS EVALUATION REPORT ({report.embedder} + {report.llm}) ===")
    print(f"Total golden cases: {report.total_cases}")
    print("\nRetrieval Ablation (Policy Q&A + Paraphrase):")
    print(f"  {'Mode':<14} {'R@1':>8} {'R@3':>8} {'R@5':>8} {'MRR':>8}")
    for row in report.retrieval_ablation:
        print(
            f"  {row.mode:<14} {row.recall_at_1:>8.4f} {row.recall_at_3:>8.4f} "
            f"{row.recall_at_5:>8.4f} {row.mrr:>8.4f}"
        )

    print("\nEnd-to-End Agent Metrics:")
    print(f"  Citation Grounding Rate : {report.citation_grounding_rate:.4f}")
    print(f"  Citation Hit Rate       : {report.citation_hit_rate:.4f}")
    print(f"  Abstention Accuracy     : {report.abstention_accuracy:.4f}")
    print(f"  False Abstention Rate   : {report.false_abstention_rate:.4f}")
    print(f"  Payout Exact-Match Rate : {report.payout_exact_match_rate:.4f}")
    print(f"  HITL Escalation Accuracy: {report.hitl_escalation_accuracy:.4f}")
    print(f"  Overall Pass Rate       : {report.overall_pass_rate:.4f}")
    print(f"  Latency p50 / p95       : {report.p50_latency_ms} ms / {report.p95_latency_ms} ms")

    if report.failures:
        print(f"\nFailures ({len(report.failures)}):")
        for fail in report.failures:
            print(f"  - [{fail.id}] ({fail.category}): {'; '.join(fail.notes)}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run Veritas Policy Agent golden evaluation suite."
    )
    parser.add_argument("--dataset", type=Path, default=Path("evals/golden_dataset.jsonl"))
    parser.add_argument("--policies", type=Path, default=Path("data/policies"))
    parser.add_argument("--embedder", choices=["hash", "local"], default="hash")
    parser.add_argument(
        "--reranker", choices=["lexical", "cross_encoder"], default="lexical"
    )
    parser.add_argument("--llm", choices=["rule", "gemini"], default="rule")
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument(
        "--gate",
        action="store_true",
        help="Exit non-zero if regression gates fail",
    )
    args = parser.parse_args()

    report = run_evaluation_suite(
        dataset_path=args.dataset,
        policies_dir=args.policies,
        embedder=_select_embedder(args.embedder),
        llm=_select_llm(args.llm),
        reranker=_select_reranker(args.reranker),
    )
    _print_summary(report)

    if args.output is not None:
        save_report(report, args.output)
        print(f"\nSaved report to {args.output}")

    if args.gate:
        hybrid = next(m for m in report.retrieval_ablation if m.mode == "hybrid_rrf")
        gates = {
            "hybrid_recall_at_5 >= 0.85": hybrid.recall_at_5 >= 0.85,
            "citation_grounding == 1.0": report.citation_grounding_rate == 1.0,
            "abstention_accuracy >= 0.90": report.abstention_accuracy >= 0.90,
            "payout_exact_match == 1.0": report.payout_exact_match_rate == 1.0,
            "hitl_escalation_accuracy == 1.0": report.hitl_escalation_accuracy == 1.0,
            "overall_pass_rate >= 0.90": report.overall_pass_rate >= 0.90,
        }
        failed_gates = [name for name, ok in gates.items() if not ok]
        if failed_gates:
            print(f"\nREGRESSION GATE FAILED: {', '.join(failed_gates)}")
            return 1
        print("\nALL REGRESSION GATES PASSED.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
