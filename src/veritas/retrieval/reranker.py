from __future__ import annotations

import re
from typing import Protocol

from veritas.retrieval.models import RetrievalResult

_WORD_RE = re.compile(r"[a-z0-9]+")


class Reranker(Protocol):
    """Second-stage reranker that refines top-N hybrid candidates for a query."""

    def rerank(
        self,
        query: str,
        candidates: list[RetrievalResult],
        top_k: int,
    ) -> list[RetrievalResult]: ...


class LexicalOverlapReranker:
    """Fast, zero-download reranker blending RRF rank signal with query-term coverage."""

    def __init__(self, overlap_weight: float = 0.015) -> None:
        self.overlap_weight = overlap_weight

    def rerank(
        self,
        query: str,
        candidates: list[RetrievalResult],
        top_k: int,
    ) -> list[RetrievalResult]:
        if not candidates:
            return []
        q_terms = {t for t in _WORD_RE.findall(query.lower()) if len(t) > 2}
        if not q_terms:
            return candidates[:top_k]

        rescored: list[tuple[float, RetrievalResult]] = []
        for item in candidates:
            c_terms = set(_WORD_RE.findall(item.chunk.text.lower()))
            coverage = len(q_terms & c_terms) / len(q_terms)
            blended = item.rrf_score + (self.overlap_weight * coverage)
            rescored.append((blended, item.model_copy(update={"rrf_score": round(blended, 6)})))

        rescored.sort(key=lambda pair: (-pair[0], pair[1].chunk.chunk_id))
        return [item for _, item in rescored[:top_k]]


class CrossEncoderReranker:
    """Semantic cross-encoder reranker backed by sentence-transformers CrossEncoder."""

    def __init__(
        self,
        model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2",
        rrf_blend: float = 0.35,
    ) -> None:
        from sentence_transformers import CrossEncoder

        self.model_name = model_name
        self.rrf_blend = rrf_blend
        self._model = CrossEncoder(model_name)

    def rerank(
        self,
        query: str,
        candidates: list[RetrievalResult],
        top_k: int,
    ) -> list[RetrievalResult]:
        if not candidates:
            return []
        pairs = [(query, c.chunk.text) for c in candidates]
        raw_scores = self._model.predict(pairs, show_progress_bar=False)

        rescored: list[tuple[float, RetrievalResult]] = []
        for cand, ce_score in zip(candidates, raw_scores, strict=True):
            # Sigmoid maps unbounded logits into (0, 1) cleanly
            import math

            prob = 1.0 / (1.0 + math.exp(-float(ce_score)))
            combined = (self.rrf_blend * cand.rrf_score) + ((1.0 - self.rrf_blend) * prob)
            rescored.append((combined, cand.model_copy(update={"rrf_score": round(combined, 6)})))

        rescored.sort(key=lambda pair: (-pair[0], pair[1].chunk.chunk_id))
        return [item for _, item in rescored[:top_k]]
