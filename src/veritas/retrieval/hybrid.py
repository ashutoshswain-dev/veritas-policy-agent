from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from difflib import get_close_matches

import numpy as np

from veritas.ingestion.models import PolicyChunk
from veritas.retrieval.embedder import Embedder
from veritas.retrieval.models import RetrievalResult
from veritas.retrieval.reranker import Reranker
from veritas.retrieval.vector_store import VectorStore

_POLICY_TOKEN_RE = re.compile(r"[a-z0-9]+(?:[-.][a-z0-9]+)*")


def tokenize_policy_text(text: str) -> list[str]:
    """Tokenize text while preserving policy codes (POL-204) and section numbers (1.2)."""
    tokens: list[str] = []
    for raw in _POLICY_TOKEN_RE.findall(text.lower()):
        tokens.append(raw)
        if "-" in raw:
            tokens.extend(part for part in raw.split("-") if part)
    return tokens


class LuceneBM25:
    """BM25 with Lucene's non-negative IDF so small corpora never collapse to zero."""

    def __init__(
        self,
        corpus: list[list[str]],
        k1: float = 1.5,
        b: float = 0.75,
    ) -> None:
        self.k1 = k1
        self.b = b
        self.corpus_size = len(corpus)
        self.doc_lengths = [len(doc) for doc in corpus]
        self.avgdl = (
            sum(self.doc_lengths) / self.corpus_size if self.corpus_size > 0 else 0.0
        )

        self.term_freqs: list[Counter[str]] = []
        doc_freqs: Counter[str] = Counter()
        for doc in corpus:
            tf = Counter(doc)
            self.term_freqs.append(tf)
            for term in tf:
                doc_freqs[term] += 1

        self.idf: dict[str, float] = {
            term: math.log(1.0 + (self.corpus_size - df + 0.5) / (df + 0.5))
            for term, df in doc_freqs.items()
        }

    def get_scores(self, query_tokens: list[str]) -> list[float]:
        if self.corpus_size == 0 or self.avgdl == 0.0 or not query_tokens:
            return [0.0] * self.corpus_size

        scores: list[float] = []
        for idx, tf in enumerate(self.term_freqs):
            score = 0.0
            doc_len = self.doc_lengths[idx]
            norm = 1.0 - self.b + self.b * (doc_len / self.avgdl)
            for token in query_tokens:
                freq = tf.get(token, 0)
                if freq == 0:
                    continue
                idf = self.idf.get(token, 0.0)
                score += idf * (freq * (self.k1 + 1.0)) / (freq + self.k1 * norm)
            scores.append(score)
        return scores


def reciprocal_rank_fusion(
    ranked_lists: dict[str, list[str]],
    k: int = 60,
    weights: dict[str, float] | None = None,
) -> list[tuple[str, float]]:
    """Merge multiple ranked chunk_id lists using Reciprocal Rank Fusion (1-indexed ranks)."""
    if k <= 0:
        raise ValueError("RRF constant k must be > 0")

    weights = weights or {}
    fused: dict[str, float] = defaultdict(float)

    for source_name, chunk_ids in ranked_lists.items():
        weight = weights.get(source_name, 1.0)
        for rank_idx, chunk_id in enumerate(chunk_ids, start=1):
            fused[chunk_id] += weight / (k + rank_idx)

    return sorted(fused.items(), key=lambda item: (-item[1], item[0]))


def _l2_normalize_matrix(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    safe_norms = np.where(norms == 0.0, 1.0, norms)
    return matrix / safe_norms


def _l2_normalize_vector(vec: np.ndarray) -> np.ndarray:
    norm = float(np.linalg.norm(vec))
    return vec / norm if norm > 0.0 else vec


class HybridRetriever:
    """Combines Lucene-style BM25, dense cosine search (with optional VectorStore), and RRF."""

    def __init__(
        self,
        chunks: list[PolicyChunk],
        embedder: Embedder,
        rrf_k: int = 60,
        bm25_weight: float = 1.0,
        dense_weight: float = 1.0,
        vector_store: VectorStore | None = None,
        reranker: Reranker | None = None,
    ) -> None:
        if not chunks:
            raise ValueError("HybridRetriever requires at least one PolicyChunk")
        if rrf_k <= 0:
            raise ValueError("rrf_k must be > 0")

        self.chunks = chunks
        self.embedder = embedder
        self.rrf_k = rrf_k
        self.bm25_weight = bm25_weight
        self.dense_weight = dense_weight
        self.vector_store = vector_store
        self.reranker = reranker

        self._chunk_by_id = {chunk.chunk_id: chunk for chunk in chunks}
        self._tokenized_corpus = [tokenize_policy_text(chunk.text) for chunk in chunks]
        self._bm25 = LuceneBM25(self._tokenized_corpus)
        self._vocab = sorted(
            {tok for doc in self._tokenized_corpus for tok in doc if len(tok) >= 5}
        )

        model_tag = f"{type(embedder).__name__}:{getattr(embedder, 'model_name', 'default')}"
        if vector_store is not None:
            cached_matrix, missing_chunks = vector_store.get_vectors_for_chunks(chunks, model_tag)
            if not missing_chunks and cached_matrix.size > 0:
                raw_matrix = cached_matrix
            else:
                raw_matrix = np.asarray(
                    embedder.embed_documents([c.text for c in chunks]),
                    dtype=np.float32,
                )
                vector_store.upsert_chunks(chunks, raw_matrix, model_tag=model_tag)
        else:
            raw_matrix = np.asarray(
                embedder.embed_documents([chunk.text for chunk in chunks]),
                dtype=np.float32,
            )

        self._doc_matrix = _l2_normalize_matrix(raw_matrix)

    def _eligible_indices(
        self,
        doc_id: str | None = None,
        category: str | None = None,
    ) -> list[int]:
        indices: list[int] = []
        for idx, chunk in enumerate(self.chunks):
            if doc_id is not None and chunk.doc_id != doc_id:
                continue
            if category is not None and chunk.category != category:
                continue
            indices.append(idx)
        return indices

    def _expand_fuzzy_tokens(self, tokens: list[str]) -> list[str]:
        """Expand unmatched tokens (>= 5 chars) via fuzzy vocabulary matching for typo tolerance."""
        expanded: list[str] = []
        seen: set[str] = set()
        for tok in tokens:
            if tok not in seen:
                expanded.append(tok)
                seen.add(tok)
            if len(tok) >= 5 and tok not in self._bm25.idf and self._vocab:
                for match in get_close_matches(tok, self._vocab, n=2, cutoff=0.8):
                    if match not in seen:
                        expanded.append(match)
                        seen.add(match)
        return expanded

    def search(
        self,
        query: str,
        top_k: int = 5,
        doc_id: str | None = None,
        category: str | None = None,
        candidate_pool: int = 20,
    ) -> list[RetrievalResult]:
        if top_k <= 0:
            raise ValueError("top_k must be > 0")
        if not query.strip():
            return []

        eligible = self._eligible_indices(doc_id=doc_id, category=category)
        if not eligible:
            return []

        pool_size = max(candidate_pool, top_k * 2)

        query_tokens = self._expand_fuzzy_tokens(tokenize_policy_text(query))
        all_bm25 = self._bm25.get_scores(query_tokens)
        bm25_scored = [
            (self.chunks[idx].chunk_id, float(all_bm25[idx]))
            for idx in eligible
            if float(all_bm25[idx]) > 0.0
        ]
        bm25_scored.sort(key=lambda item: (-item[1], item[0]))
        bm25_top = bm25_scored[:pool_size]
        bm25_ranks = {cid: rank for rank, (cid, _) in enumerate(bm25_top, start=1)}
        bm25_scores = dict(bm25_top)

        query_vec = _l2_normalize_vector(
            np.asarray(self.embedder.embed_query(query), dtype=np.float32)
        )
        all_dense = self._doc_matrix @ query_vec
        dense_scored = [
            (self.chunks[idx].chunk_id, float(all_dense[idx]))
            for idx in eligible
        ]
        dense_scored.sort(key=lambda item: (-item[1], item[0]))
        dense_top = dense_scored[:pool_size]
        dense_ranks = {cid: rank for rank, (cid, _) in enumerate(dense_top, start=1)}
        dense_scores = dict(dense_top)

        fused = reciprocal_rank_fusion(
            ranked_lists={
                "bm25": [cid for cid, _ in bm25_top],
                "dense": [cid for cid, _ in dense_top],
            },
            k=self.rrf_k,
            weights={"bm25": self.bm25_weight, "dense": self.dense_weight},
        )

        rerank_limit = top_k * 2 if self.reranker is not None else top_k
        results: list[RetrievalResult] = [
            RetrievalResult(
                chunk=self._chunk_by_id[cid],
                rrf_score=rrf_score,
                bm25_rank=bm25_ranks.get(cid),
                dense_rank=dense_ranks.get(cid),
                bm25_score=bm25_scores.get(cid),
                dense_score=dense_scores.get(cid),
            )
            for cid, rrf_score in fused[:rerank_limit]
        ]

        if self.reranker is not None:
            return self.reranker.rerank(query=query, candidates=results, top_k=top_k)
        return results[:top_k]
