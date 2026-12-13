from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel

from veritas.ingestion.chunker import (
    chunk_markdown_document,
    extract_pdf_bytes,
    load_policy_corpus,
)
from veritas.ingestion.models import PolicyChunk


class IngestResult(BaseModel):
    doc_id: str
    sha256: str
    deduplicated: bool
    chunks_added: int
    total_corpus_chunks: int


class PolicyCorpusManager:
    """Manages policy files + SHA-256 deduplication ledger + live chunk list."""

    def __init__(self, policies_dir: Path | str, state_db_path: Path | str) -> None:
        self.policies_dir = Path(policies_dir)
        self.policies_dir.mkdir(parents=True, exist_ok=True)
        self.state_db_path = Path(state_db_path)
        self.state_db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        self._chunks: list[PolicyChunk] = load_policy_corpus(self.policies_dir)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.state_db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS ingested_documents (
                    doc_id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL,
                    sha256 TEXT NOT NULL,
                    chunk_count INTEGER NOT NULL,
                    ingested_at TEXT NOT NULL
                );
                """
            )

    @property
    def chunks(self) -> list[PolicyChunk]:
        return list(self._chunks)

    def ingest_markdown_document(
        self,
        *,
        doc_id: str,
        title: str,
        category: str,
        effective_date: str,
        body_markdown: str,
    ) -> IngestResult:
        clean_doc_id = doc_id.strip().upper()
        formatted = (
            f"---\n"
            f"doc_id: {clean_doc_id}\n"
            f"title: {title.strip()}\n"
            f"effective_date: {effective_date.strip()}\n"
            f"category: {category.strip()}\n"
            f"---\n\n"
            f"{body_markdown.strip()}\n"
        )
        digest = hashlib.sha256(formatted.encode("utf-8")).hexdigest()
        filename = f"{clean_doc_id.lower().replace('-', '_')}.md"
        target_path = self.policies_dir / filename

        with self._connect() as conn:
            existing = conn.execute(
                "SELECT sha256, chunk_count FROM ingested_documents WHERE doc_id = ?",
                (clean_doc_id,),
            ).fetchone()

        if existing is not None and existing["sha256"] == digest:
            return IngestResult(
                doc_id=clean_doc_id,
                sha256=digest,
                deduplicated=True,
                chunks_added=0,
                total_corpus_chunks=len(self._chunks),
            )

        target_path.write_text(formatted, encoding="utf-8")
        new_doc_chunks = chunk_markdown_document(formatted, source_path=str(target_path))

        # Replace any existing chunks for this doc_id and keep deterministic order
        remaining = [c for c in self._chunks if c.doc_id != clean_doc_id]
        self._chunks = remaining + new_doc_chunks

        now = datetime.now(UTC).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO ingested_documents
                (doc_id, filename, sha256, chunk_count, ingested_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (clean_doc_id, filename, digest, len(new_doc_chunks), now),
            )

        return IngestResult(
            doc_id=clean_doc_id,
            sha256=digest,
            deduplicated=False,
            chunks_added=len(new_doc_chunks),
            total_corpus_chunks=len(self._chunks),
        )


    def ingest_pdf_bytes(
        self,
        *,
        doc_id: str,
        title: str,
        category: str,
        effective_date: str,
        pdf_bytes: bytes,
    ) -> IngestResult:
        extracted_markdown = extract_pdf_bytes(pdf_bytes)
        return self.ingest_markdown_document(
            doc_id=doc_id,
            title=title,
            category=category,
            effective_date=effective_date,
            body_markdown=extracted_markdown,
        )

    def dump_state_json(self) -> str:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM ingested_documents ORDER BY doc_id").fetchall()
        return json.dumps([dict(r) for r in rows], indent=2)
