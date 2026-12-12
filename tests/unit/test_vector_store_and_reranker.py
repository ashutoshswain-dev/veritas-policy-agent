from pathlib import Path

from veritas.ingestion.chunker import load_policy_corpus
from veritas.retrieval.embedder import DeterministicHashEmbedder
from veritas.retrieval.hybrid import HybridRetriever
from veritas.retrieval.reranker import LexicalOverlapReranker
from veritas.retrieval.vector_store import SqliteVectorStore
from veritas.tools.db import PolicyDatabase
from veritas.tools.mcp_client import MCPToolRunner
from veritas.tools.mcp_server import create_mcp_server


def test_sqlite_vector_store_persists_across_instances(tmp_path: Path) -> None:
    chunks = load_policy_corpus(Path("data/policies"))
    embedder = DeterministicHashEmbedder()
    db_file = tmp_path / "vec_cache.db"

    store1 = SqliteVectorStore(db_file)
    retriever1 = HybridRetriever(chunks=chunks, embedder=embedder, vector_store=store1)
    res1 = retriever1.search("ICU room rent limit", top_k=2)
    store1.close()

    # Reopen from disk with a spy embedder that fails if embed_documents is called
    class _NoRecomputeEmbedder(DeterministicHashEmbedder):
        def embed_documents(self, texts: list[str]):
            raise AssertionError("Expected cached vectors from SqliteVectorStore; got recompute")

    store2 = SqliteVectorStore(db_file)
    retriever2 = HybridRetriever(
        chunks=chunks, embedder=_NoRecomputeEmbedder(), vector_store=store2
    )
    res2 = retriever2.search("ICU room rent limit", top_k=2)
    store2.close()

    assert [r.chunk.chunk_id for r in res1] == [r.chunk.chunk_id for r in res2]


def test_reranker_and_mcp_client_runner(tmp_path: Path) -> None:
    chunks = load_policy_corpus(Path("data/policies"))
    retriever = HybridRetriever(
        chunks=chunks,
        embedder=DeterministicHashEmbedder(),
        reranker=LexicalOverlapReranker(),
    )
    hits = retriever.search("checked baggage PIR 24 hours", top_k=2)
    assert len(hits) == 2

    db = PolicyDatabase(tmp_path / "mcp_runner.db")
    db.seed_sample_data()
    runner = MCPToolRunner(create_mcp_server(db))

    member = runner.lookup_member_policy("MEM-1001")
    assert member is not None
    assert member.policy_code == "POL-204"

    payout = runner.calculate_policy_payout(
        member_id="MEM-1001",
        claim_date="2026-06-01",
        claim_type="hospitalization",
        claimed_amount_inr=80000.0,
        room_days=4,
        daily_room_rate_inr=7000.0,
    )
    assert payout is not None
    assert payout.approved_payout_inr == 62000.0
