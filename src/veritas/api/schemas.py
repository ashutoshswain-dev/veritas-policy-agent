from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from veritas.agent.state import FinalAnswer
from veritas.observability.audit import AuditEvent


class QueryRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    thread_id: str | None = Field(
        default=None,
        description="Optional thread ID for persistent LangGraph checkpointing",
    )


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
