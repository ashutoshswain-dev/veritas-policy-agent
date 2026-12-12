from __future__ import annotations

from veritas.tools.models import (
    MemberPolicyRecord,
    PayoutBreakdown,
    PayoutCalculationRequest,
)

HIGH_VALUE_THRESHOLD_INR = 150_000.0
POL204_ANNUAL_DEDUCTIBLE_INR = 10_000.0
POL204_SENIOR_AGE = 60
POL204_SENIOR_COPAY_RATE = 0.15
POL309_DELAY_MIN_HOURS = 6.0
POL309_DELAY_CAP_INR = 15_000.0
POL309_CANCELLATION_CAP_INR = 100_000.0
POL309_BAGGAGE_CAP_INR = 40_000.0
POL309_MEDICAL_DEDUCTIBLE_INR = 5_000.0


def _denied(
    policy_code: str,
    claimed_amount_inr: float,
    reason: str,
    rule: str,
) -> PayoutBreakdown:
    return PayoutBreakdown(
        eligible=False,
        denial_reason=reason,
        policy_code=policy_code,
        claimed_amount_inr=claimed_amount_inr,
        approved_payout_inr=0.0,
        requires_human_approval=False,
        applied_rules=[rule],
    )


def _adjudicate_pol_204(
    member: MemberPolicyRecord,
    req: PayoutCalculationRequest,
) -> PayoutBreakdown:
    if req.is_excluded_procedure:
        return _denied(
            member.policy_code,
            req.claimed_amount_inr,
            "Procedure falls under standard exclusions (cosmetic/experimental/dental/optical).",
            "POL-204 Section 3.1: Standard Exclusions",
        )

    days_active = (req.claim_date - member.start_date).days
    if days_active < 30 and not req.is_emergency_accident:
        return _denied(
            member.policy_code,
            req.claimed_amount_inr,
            f"Claim falls within the 30-day initial waiting period ({days_active} days elapsed).",
            "POL-204 Section 2.1: Initial Waiting Period",
        )

    if req.is_named_procedure and days_active < 365:
        return _denied(
            member.policy_code,
            req.claimed_amount_inr,
            "Specific named procedures carry a 12-month waiting period.",
            "POL-204 Section 2.3: Specific Named Procedures",
        )

    if req.is_pre_existing_related and days_active < 730:
        return _denied(
            member.policy_code,
            req.claimed_amount_inr,
            "Pre-existing conditions require a 24-month continuous coverage waiting period.",
            "POL-204 Section 2.2: Pre-Existing Diseases (PED)",
        )

    applied_rules: list[str] = []
    escalation_reasons: list[str] = []
    admissible = req.claimed_amount_inr

    room_rent_disallowed = 0.0
    if req.room_days > 0 and req.daily_room_rate_inr > 0:
        cap_rate = 0.02 if req.is_icu else 0.01
        daily_cap = member.annual_sum_insured_inr * cap_rate
        if req.daily_room_rate_inr > daily_cap:
            room_rent_disallowed = round((req.daily_room_rate_inr - daily_cap) * req.room_days, 2)
            admissible = max(0.0, admissible - room_rent_disallowed)
            applied_rules.append(
                f"POL-204 Section 1.1: Room rent cap applied (INR {daily_cap:,.0f}/day)"
            )

    deductible_applied = 0.0
    if req.is_emergency_accident:
        applied_rules.append("POL-204 Section 1.2: Emergency trauma deductible waiver")
    else:
        remaining_deductible = max(0.0, POL204_ANNUAL_DEDUCTIBLE_INR - member.deductible_used_inr)
        deductible_applied = round(min(admissible, remaining_deductible), 2)
        admissible = max(0.0, admissible - deductible_applied)
        if deductible_applied > 0:
            applied_rules.append(
                f"POL-204 Section 1.2: Annual deductible applied (INR {deductible_applied:,.2f})"
            )

    copay_applied = 0.0
    if member.age_at_inception >= POL204_SENIOR_AGE and admissible > 0:
        copay_applied = round(admissible * POL204_SENIOR_COPAY_RATE, 2)
        admissible = max(0.0, admissible - copay_applied)
        applied_rules.append("POL-204 Section 1.2: Senior citizen 15% co-payment")

    remaining_sum_insured = max(0.0, member.annual_sum_insured_inr - member.ytd_claimed_inr)
    sum_insured_cap_applied = 0.0
    if admissible > remaining_sum_insured:
        sum_insured_cap_applied = round(admissible - remaining_sum_insured, 2)
        admissible = remaining_sum_insured
        applied_rules.append("POL-204 Section 1.1: Annual sum insured cap reached")

    approved_payout = round(admissible, 2)
    if approved_payout > HIGH_VALUE_THRESHOLD_INR:
        escalation_reasons.append(
            "Approved payout exceeds INR 150,000 underwriter gate (POL-204 Section 3.2)."
        )
    if req.is_disputed_ped:
        escalation_reasons.append(
            "Claim involves a disputed pre-existing disease clause (POL-204 Section 3.2)."
        )

    return PayoutBreakdown(
        eligible=True,
        policy_code=member.policy_code,
        claimed_amount_inr=req.claimed_amount_inr,
        room_rent_disallowed_inr=room_rent_disallowed,
        deductible_applied_inr=deductible_applied,
        copay_applied_inr=copay_applied,
        sum_insured_cap_applied_inr=sum_insured_cap_applied,
        approved_payout_inr=approved_payout,
        requires_human_approval=bool(escalation_reasons),
        escalation_reasons=escalation_reasons,
        applied_rules=applied_rules,
    )


def _adjudicate_pol_309(
    member: MemberPolicyRecord,
    req: PayoutCalculationRequest,
) -> PayoutBreakdown:
    applied_rules: list[str] = []
    escalation_reasons: list[str] = []
    admissible = req.claimed_amount_inr
    deductible_applied = 0.0
    cap_applied = 0.0

    if req.claim_type == "trip_delay":
        if req.delay_hours <= POL309_DELAY_MIN_HOURS:
            return _denied(
                member.policy_code,
                req.claimed_amount_inr,
                f"Flight delay of {req.delay_hours}h does not exceed the 6-hour threshold.",
                "POL-309 Section 1.1: Trip Delay Benefit",
            )
        if admissible > POL309_DELAY_CAP_INR:
            cap_applied = round(admissible - POL309_DELAY_CAP_INR, 2)
            admissible = POL309_DELAY_CAP_INR
        applied_rules.append("POL-309 Section 1.1: Trip delay reimbursement (INR 15,000 cap)")
    elif req.claim_type == "trip_cancellation":
        if admissible > POL309_CANCELLATION_CAP_INR:
            cap_applied = round(admissible - POL309_CANCELLATION_CAP_INR, 2)
            admissible = POL309_CANCELLATION_CAP_INR
        applied_rules.append("POL-309 Section 1.2: Trip cancellation limit (INR 100,000 cap)")
    elif req.claim_type == "baggage_loss":
        if admissible > POL309_BAGGAGE_CAP_INR:
            cap_applied = round(admissible - POL309_BAGGAGE_CAP_INR, 2)
            admissible = POL309_BAGGAGE_CAP_INR
        applied_rules.append("POL-309 Section 2.1: Checked baggage loss limit (INR 40,000 cap)")
    elif req.claim_type == "overseas_medical":
        deductible_applied = round(min(admissible, POL309_MEDICAL_DEDUCTIBLE_INR), 2)
        admissible = max(0.0, admissible - deductible_applied)
        remaining_sum = max(0.0, member.annual_sum_insured_inr - member.ytd_claimed_inr)
        if admissible > remaining_sum:
            cap_applied = round(admissible - remaining_sum, 2)
            admissible = remaining_sum
        applied_rules.append(
            "POL-309 Section 2.2: Overseas emergency medical (INR 5,000 fixed deductible)"
        )
    else:
        return _denied(
            member.policy_code,
            req.claimed_amount_inr,
            f"Claim type '{req.claim_type}' is not covered under POL-309.",
            "POL-309: Scope of Coverage",
        )

    approved_payout = round(admissible, 2)
    if approved_payout > HIGH_VALUE_THRESHOLD_INR:
        escalation_reasons.append(
            "Approved payout exceeds INR 150,000 senior claims officer gate (POL-309 Section 2.2)."
        )

    return PayoutBreakdown(
        eligible=True,
        policy_code=member.policy_code,
        claimed_amount_inr=req.claimed_amount_inr,
        deductible_applied_inr=deductible_applied,
        sum_insured_cap_applied_inr=cap_applied,
        approved_payout_inr=approved_payout,
        requires_human_approval=bool(escalation_reasons),
        escalation_reasons=escalation_reasons,
        applied_rules=applied_rules,
    )


def calculate_claim_payout(
    member: MemberPolicyRecord,
    req: PayoutCalculationRequest,
) -> PayoutBreakdown:
    """Deterministic policy adjudication engine matching POL-204 and POL-309 clauses."""
    if member.policy_status != "ACTIVE" or not (
        member.start_date <= req.claim_date <= member.end_date
    ):
        return _denied(
            member.policy_code,
            req.claimed_amount_inr,
            "Policy is not active on the requested claim date.",
            "General Eligibility: Active Coverage Period",
        )

    if member.policy_code == "POL-204":
        return _adjudicate_pol_204(member, req)
    if member.policy_code == "POL-309":
        return _adjudicate_pol_309(member, req)

    return _denied(
        member.policy_code,
        req.claimed_amount_inr,
        f"Unsupported policy code: {member.policy_code}",
        "General Eligibility: Supported Policy Schedule",
    )
