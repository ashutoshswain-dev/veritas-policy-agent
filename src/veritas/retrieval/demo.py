from pathlib import Path

from veritas.ingestion.chunker import load_policy_corpus
from veritas.retrieval.embedder import LocalSentenceEmbedder
from veritas.retrieval.hybrid import HybridRetriever

DEMO_QUERIES = [
    "What is the ICU room rent limit in POL-204?",
    "My flight was delayed 8 hours because of a storm — how much can I claim?",
    "Can I claim for an experimental cosmetic procedure?",
]


def main() -> None:
    chunks = load_policy_corpus(Path("data/policies"))
    print(f"Loaded {len(chunks)} chunks. Initializing LocalSentenceEmbedder...")
    embedder = LocalSentenceEmbedder()
    retriever = HybridRetriever(chunks=chunks, embedder=embedder)

    for query in DEMO_QUERIES:
        print(f"\n=== QUERY: {query} ===")
        for rank, res in enumerate(retriever.search(query, top_k=3), start=1):
            print(
                f"  #{rank} [{res.chunk.chunk_id}] rrf={res.rrf_score:.4f} "
                f"(bm25_rank={res.bm25_rank}, dense_rank={res.dense_rank}) "
                f"| {res.chunk.section_path}"
            )


if __name__ == "__main__":
    main()
