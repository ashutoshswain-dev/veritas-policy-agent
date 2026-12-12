from pydantic import BaseModel, Field


class DocumentMetadata(BaseModel):
    doc_id: str
    title: str
    category: str
    effective_date: str
    source_path: str


class PolicyChunk(BaseModel):
    chunk_id: str = Field(..., description="Deterministic identifier, e.g. POL-204::0001")
    doc_id: str
    title: str
    category: str
    section_path: str = Field(..., description="Hierarchical heading trail")
    text: str = Field(..., description="Chunk text prefixed with section context")
    raw_text: str = Field(..., description="Original body text without synthetic header")
    word_count: int
