from pathlib import Path

import numpy as np
import pytest

from veritas.ingestion.chunker import load_policy_corpus
from veritas.ingestion.models import PolicyChunk
from veritas.retrieval.embedder import DeterministicHashEmbedder
from veritas.retrieval.hybrid import (
    HybridRetriever,
    reciprocal_rank_fusion,
    tokenize_policy_text,
)


class _ControlledEmbedder:
    """Test double returning explicit vectors so we can test dense vs. BM25 fusion."""

    def __init__(self, doc_vectors: dict[str, list[float]], query_vector: list[float]) -> None:
        self._doc_vectors = doc_vectors
        self._query_vector = np.asarray(query_vector, dtype=np.float32)

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        rows = []
        for text in texts:
            matched = [0.0, 1.0]
            for key, vec in self._doc_vectors.items():
                if key in text:
                    matched = vec
                    break
            rows.append(matched)
        return np.asarray(rows, dtype=np.float32)

    def embed_query(self, query: str) -> np.ndarray:
        return self._query_vector


def _make_chunk(chunk_id: str, doc_id: str, category: str, text: str) -> PolicyChunk:
    return PolicyChunk(
        chunk_id=chunk_id,
        doc_id=doc_id,
        title=f"Policy {doc_id}",
        category=category,
        section_path="Section 1",
        text=text,
        raw_text=text,
        word_count=len(text.split()),
    )


def test_policy_tokenizer_preserves_codes_and_section_numbers() -> None:
    tokens = tokenize_policy_text("Under POL-204 Section 1.2, ICU limit is INR 10,000.")
    assert "pol-204" in tokens
    assert "204" in tokens
    assert "1.2" in tokens


def test_reciprocal_rank_fusion_exact_math() -> None:
    fused = reciprocal_rank_fusion(
        ranked_lists={
            "bm25": ["A", "B", "C"],
            "dense": ["B", "A", "D"],
        },
        k=60,
    )
    scores = dict(fused)
    expected_ab = (1.0 / 61.0) + (1.0 / 62.0)
    assert scores["A"] == pytest.approx(expected_ab)
    assert scores["B"] == pytest.approx(expected_ab)
    assert fused[0][0] == "A"
    assert fused[1][0] == "B"


def test_hybrid_lifts_exact_policy_code_when_dense_is_ambiguous() -> None:
    chunks = [
        _make_chunk("C1", "POL-101", "health", "Standard medical plan hospitalization rules"),
        _make_chunk("C2", "POL-204", "health", "POL-204 room rent cap is INR 5000 per day"),
    ]
    embedder = _ControlledEmbedder(
        doc_vectors={"POL-101": [1.0, 0.0], "POL-204": [1.0, 0.0]},
        query_vector=[1.0, 0.0],
    )
    retriever = HybridRetriever(chunks=chunks, embedder=embedder)

    results = retriever.search("POL-204 room rent", top_k=2)
    assert results[0].chunk.chunk_id == "C2"
    assert results[0].bm25_rank == 1


def test_hybrid_recovers_semantic_match_with_zero_keyword_overlap() -> None:
    chunks = [
        _make_chunk(
            "C1", "POL-204", "health", "Cataract surgery carries a 12-month waiting period"
        ),
        _make_chunk("C2", "POL-309", "travel", "Checked baggage loss reimbursed up to INR 40000"),
    ]
    embedder = _ControlledEmbedder(
        doc_vectors={"Cataract": [0.0, 1.0], "baggage": [1.0, 0.0]},
        query_vector=[1.0, 0.0],
    )
    retriever = HybridRetriever(chunks=chunks, embedder=embedder)

    results = retriever.search("lost suitcase reimbursement", top_k=2)
    assert results[0].chunk.chunk_id == "C2"
    assert results[0].bm25_rank is None
    assert results[0].dense_rank == 1


def test_metadata_filter_prevents_cross_policy_leakage() -> None:
    chunks = load_policy_corpus(Path("data/policies"))
    retriever = HybridRetriever(chunks=chunks, embedder=DeterministicHashEmbedder())

    results = retriever.search("INR 150,000 human approval", top_k=5, doc_id="POL-309")
    assert len(results) > 0
    assert all(r.chunk.doc_id == "POL-309" for r in results)


def test_invalid_top_k_raises_value_error() -> None:
    chunks = load_policy_corpus(Path("data/policies"))
    retriever = HybridRetriever(chunks=chunks, embedder=DeterministicHashEmbedder())
    with pytest.raises(ValueError, match="top_k"):
        retriever.search("deductible", top_k=0)
