from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

ClaimType = Literal[
    "hospitalization",
    "trip_delay",
    "trip_cancellation",
    "baggage_loss",
    "overseas_medical",
]


class MemberPolicyRecord(BaseModel):
    member_id: str
    full_name: str
    age_at_inception: int
    policy_code: str
    policy_status: Literal["ACTIVE", "EXPIRED", "SUSPENDED"]
    start_date: date
    end_date: date
    annual_sum_insured_inr: float
    deductible_used_inr: float
    ytd_claimed_inr: float
    declared_peds: list[str] = Field(default_factory=list)


class ClaimHistoryRecord(BaseModel):
    claim_id: str
    member_id: str
    policy_code: str
    claim_date: date
    claim_type: str
    claimed_amount_inr: float
    approved_amount_inr: float
    status: str


class PayoutCalculationRequest(BaseModel):
    member_id: str
    claim_date: date
    claim_type: ClaimType
    claimed_amount_inr: float = Field(..., gt=0)
    room_days: int = Field(default=0, ge=0)
    daily_room_rate_inr: float = Field(default=0.0, ge=0.0)
    is_icu: bool = False
    is_emergency_accident: bool = False
    is_pre_existing_related: bool = False
    is_disputed_ped: bool = False
    is_named_procedure: bool = False
    is_excluded_procedure: bool = False
    delay_hours: float = Field(default=0.0, ge=0.0)


class PayoutBreakdown(BaseModel):
    eligible: bool
    denial_reason: str | None = None
    policy_code: str
    claimed_amount_inr: float
    room_rent_disallowed_inr: float = 0.0
    deductible_applied_inr: float = 0.0
    copay_applied_inr: float = 0.0
    sum_insured_cap_applied_inr: float = 0.0
    approved_payout_inr: float = 0.0
    requires_human_approval: bool = False
    escalation_reasons: list[str] = Field(default_factory=list)
    applied_rules: list[str] = Field(default_factory=list)
