from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from veritas.agent.state import Citation, CriticFinding, FinalAnswer
from veritas.ingestion.claim_parser import ParsedClaimBill
from veritas.ingestion.registry import IngestResult
from veritas.observability.audit import AuditEvent
from veritas.tools.models import PayoutBreakdown

__all__ = [
    "ApprovalRequest",
    "AuditTrailResponse",
    "ClaimPdfAdjudicationResponse",
    "HealthResponse",
    "IngestResult",
    "PolicyIngestRequest",
    "QueryRequest",
    "QueryResponse",
    "ThreadStateResponse",
]


class QueryRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    thread_id: str | None = Field(
        default=None,
        description="Optional thread ID for persistent LangGraph checkpointing",
    )
    quoted_turn: dict[str, Any] | None = Field(
        default=None,
        description="Optional quoted turn metadata (e.g. {'turn_index': 2, 'excerpt': '...'})",
    )


class PolicyIngestRequest(BaseModel):
    doc_id: str = Field(..., min_length=2, max_length=32)
    title: str = Field(..., min_length=2, max_length=200)
    category: str = Field(default="compliance_policy", min_length=2, max_length=80)
    effective_date: str = Field(default="2026-01-01", min_length=8, max_length=32)
    body_markdown: str = Field(..., min_length=10, max_length=50000)


class ApprovalRequest(BaseModel):
    approved: bool
    reviewer: str = Field(..., min_length=1, max_length=120)
    notes: str = Field(default="", max_length=1000)


class QueryResponse(BaseModel):
    thread_id: str
    request_id: str
    status: Literal["COMPLETED", "PENDING_APPROVAL"]
    trace: list[str] = Field(default_factory=list)
    final_answer: FinalAnswer | None = None
    interrupt_payload: dict[str, Any] | None = None
    latency_ms: float


class ThreadStateResponse(BaseModel):
    thread_id: str
    status: Literal["COMPLETED", "PENDING_APPROVAL"]
    next_nodes: list[str] = Field(default_factory=list)
    trace: list[str] = Field(default_factory=list)
    final_answer: FinalAnswer | None = None
    interrupt_payload: dict[str, Any] | None = None


class AuditTrailResponse(BaseModel):
    thread_id: str
    events: list[AuditEvent] = Field(default_factory=list)


class HealthResponse(BaseModel):
    status: Literal["ok"]
    chunks_indexed: int
    llm_mode: str
    embedder_mode: str


class ClaimPdfAdjudicationResponse(BaseModel):
    thread_id: str
    request_id: str
    status: Literal["COMPLETED", "PENDING_APPROVAL"]
    member_id: str
    policy_code: str
    parsed_bill: ParsedClaimBill
    deduction_ledger: PayoutBreakdown
    cited_sections: list[Citation] = Field(default_factory=list)
    critic_findings: list[CriticFinding] = Field(default_factory=list)
    markdown_table: str
    latency_ms: float
