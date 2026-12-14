from __future__ import annotations

from typing import Any, Literal, TypedDict

from pydantic import BaseModel, Field

from veritas.ingestion.models import PolicyChunk
from veritas.tools.models import ClaimType, MemberPolicyRecord, PayoutBreakdown


class RouteDecision(BaseModel):
    intent: Literal[
        "policy_qa",
        "claim_adjudication",
        "compare",
        "general_chat",
        "clarify",
        "out_of_scope",
    ]
    policy_code: str | None = None
    policy_codes: list[str] = Field(default_factory=list)
    member_id: str | None = None
    claim_date: str | None = None
    claim_type: ClaimType | None = None
    claimed_amount_inr: float | None = None
    room_days: int = 0
    daily_room_rate_inr: float = 0.0
    is_icu: bool = False
    is_emergency_accident: bool = False
    is_pre_existing_related: bool = False
    is_disputed_ped: bool = False
    is_named_procedure: bool = False
    is_excluded_procedure: bool = False
    delay_hours: float = 0.0
    clarification_question: str | None = None


class RelevanceGrade(BaseModel):
    is_relevant: bool
    reasoning: str
    rewritten_query: str | None = None


class Citation(BaseModel):
    chunk_id: str
    doc_id: str
    section_path: str


class CriticFinding(BaseModel):
    severity: Literal["INFO", "WARNING", "BLOCKER"]
    rule_code: str
    explanation: str
    chunk_id: str | None = None


class FinalAnswer(BaseModel):
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    abstained: bool = False
    requires_human_approval: bool = False
    escalation_reasons: list[str] = Field(default_factory=list)
    approved_payout_inr: float | None = None
    human_review_status: Literal["NOT_REQUIRED", "PENDING", "APPROVED", "REJECTED"] = (
        "NOT_REQUIRED"
    )
    reviewer: str | None = None
    reviewer_notes: str | None = None
    critic_findings: list[CriticFinding] = Field(default_factory=list)
    suggested_followups: list[str] = Field(default_factory=list)


class AgentState(TypedDict, total=False):
    query: str
    messages: list[dict[str, str]]
    prior_conversations: list[dict[str, str]]
    quoted_turn: dict[str, Any] | None
    active_query: str
    route: RouteDecision | None
    retrieved_chunks: list[PolicyChunk]
    retrieval_scores: list[float]
    evidence_relevant: bool
    grade_reasoning: str
    rewrite_count: int
    max_rewrites: int
    member_policy: MemberPolicyRecord | None
    payout_breakdown: PayoutBreakdown | None
    critic_findings: list[CriticFinding]
    final_answer: FinalAnswer | None
    trace: list[str]
