from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Protocol

import numpy as np

from veritas.ingestion.models import PolicyChunk


class VectorStore(Protocol):
    """Persistent or in-memory index mapping chunk_id to L2-normalized embedding vectors."""

    def upsert_chunks(
        self,
        chunks: list[PolicyChunk],
        vectors: np.ndarray,
        model_tag: str,
    ) -> None: ...

    def get_vectors_for_chunks(
        self,
        chunks: list[PolicyChunk],
        model_tag: str,
    ) -> tuple[np.ndarray, list[PolicyChunk]]:
        """Return (matrix, missing_chunks) where matrix has shape (len(chunks), dim)."""
        ...


class SqliteVectorStore:
    """SQLite-backed dense vector store so embeddings persist across restarts without recompute."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        if db_path is None or str(db_path) == ":memory:":
            self._conn = sqlite3.connect(":memory:", check_same_thread=False)
        else:
            path = Path(db_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._init_schema()

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS vector_index (
                    chunk_id TEXT NOT NULL,
                    model_tag TEXT NOT NULL,
                    content_hash TEXT NOT NULL,
                    dim INTEGER NOT NULL,
                    vector_json TEXT NOT NULL,
                    PRIMARY KEY (chunk_id, model_tag)
                );
                """
            )

    @staticmethod
    def _hash_chunk(chunk: PolicyChunk) -> str:
        return hashlib.sha256(chunk.text.encode("utf-8")).hexdigest()

    def upsert_chunks(
        self,
        chunks: list[PolicyChunk],
        vectors: np.ndarray,
        model_tag: str,
    ) -> None:
        if not chunks:
            return
        arr = np.asarray(vectors, dtype=np.float32)
        if arr.ndim != 2 or arr.shape[0] != len(chunks):
            raise ValueError("vectors shape must be (len(chunks), dim)")

        dim = int(arr.shape[1])
        rows = [
            (
                chunk.chunk_id,
                model_tag,
                self._hash_chunk(chunk),
                dim,
                json.dumps([round(float(x), 7) for x in arr[i]]),
            )
            for i, chunk in enumerate(chunks)
        ]
        with self._conn:
            self._conn.executemany(
                """
                INSERT OR REPLACE INTO vector_index (
                    chunk_id, model_tag, content_hash, dim, vector_json
                ) VALUES (?, ?, ?, ?, ?)
                """,
                rows,
            )

    def get_vectors_for_chunks(
        self,
        chunks: list[PolicyChunk],
        model_tag: str,
    ) -> tuple[np.ndarray, list[PolicyChunk]]:
        cached_by_id: dict[str, np.ndarray] = {}
        missing: list[PolicyChunk] = []

        for chunk in chunks:
            cur = self._conn.execute(
                """
                SELECT content_hash, vector_json FROM vector_index
                WHERE chunk_id = ? AND model_tag = ?
                """,
                (chunk.chunk_id, model_tag),
            ).fetchone()
            if cur is not None and cur[0] == self._hash_chunk(chunk):
                vec = np.asarray(json.loads(cur[1]), dtype=np.float32)
                cached_by_id[chunk.chunk_id] = vec
            else:
                missing.append(chunk)

        if missing or not cached_by_id:
            return np.zeros((0, 0), dtype=np.float32), missing

        ordered = [cached_by_id[c.chunk_id] for c in chunks]
        return np.vstack(ordered).astype(np.float32), []

    def close(self) -> None:
        self._conn.close()
