from pydantic import BaseModel, Field

from veritas.ingestion.models import PolicyChunk


class RetrievalResult(BaseModel):
    chunk: PolicyChunk
    rrf_score: float = Field(..., description="Fused Reciprocal Rank Fusion score")
    bm25_rank: int | None = Field(default=None, description="1-indexed BM25 rank if matched")
    dense_rank: int | None = Field(default=None, description="1-indexed dense cosine rank")
    bm25_score: float | None = None
    dense_score: float | None = None
