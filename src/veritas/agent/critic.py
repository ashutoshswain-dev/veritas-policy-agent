from __future__ import annotations

from datetime import date
from typing import Any

from veritas.agent.state import CriticFinding, RouteDecision
from veritas.ingestion.models import PolicyChunk
from veritas.tools.models import MemberPolicyRecord, PayoutBreakdown

_EXCLUSION_KEYWORDS = (
    "cosmetic",
    "experimental",
    "dental",
    "optical",
    "non-payable",
    "self-inflicted",
    "alcohol",
)


def _find_matching_chunk_id(chunks: list[PolicyChunk], *keywords: str) -> str | None:
    lower_kws = [k.lower() for k in keywords if k]
    for chunk in chunks:
        haystack = f"{chunk.section_path} {chunk.text}".lower()
        if any(kw in haystack for kw in lower_kws):
            return chunk.chunk_id
    return chunks[0].chunk_id if chunks else None


def run_exclusion_critic(
    *,
    route: RouteDecision | None,
    member: MemberPolicyRecord | None,
    payout: PayoutBreakdown | None,
    chunks: list[PolicyChunk],
    query: str = "",
    line_items: list[Any] | None = None,
) -> list[CriticFinding]:
    """Cross-examine a claim against retrieved exclusions, waiting periods, and anomalies."""
    findings: list[CriticFinding] = []
    lower_q = query.lower()

    # 1. Duplicate or anomalous line items (for itemized bills)
    if line_items:
        seen_items: set[tuple[str, float]] = set()
        item_sum = 0.0
        for item in line_items:
            desc = str(getattr(item, "description", "")).strip()
            amt = float(getattr(item, "amount_inr", 0.0))
            item_sum += amt
            key = (desc.lower(), round(amt, 2))
            if key in seen_items:
                findings.append(
                    CriticFinding(
                        severity="BLOCKER",
                        rule_code="CRITIC-DUP-LINE-ITEM",
                        explanation=(
                            f"Duplicate line item detected: '{desc}' (INR {amt:,.2f})."
                        ),
                        chunk_id=_find_matching_chunk_id(chunks, "fraud", "exclusion", "audit"),
                    )
                )
            else:
                seen_items.add(key)

        if payout and item_sum > 0 and abs(item_sum - payout.claimed_amount_inr) > 1000.0:
            findings.append(
                CriticFinding(
                    severity="WARNING",
                    rule_code="CRITIC-BILL-SUM-MISMATCH",
                    explanation=(
                        f"Sum of extracted line items (INR {item_sum:,.2f}) differs from "
                        f"total billed amount (INR {payout.claimed_amount_inr:,.2f})."
                    ),
                    chunk_id=_find_matching_chunk_id(chunks, "claim", "billing", "deductible"),
                )
            )

    # 2. Policy status check
    if member is not None and member.policy_status != "ACTIVE":
        findings.append(
            CriticFinding(
                severity="BLOCKER",
                rule_code="CRITIC-POLICY-INACTIVE",
                explanation=(
                    f"Member {member.member_id} policy status is {member.policy_status}."
                ),
                chunk_id=_find_matching_chunk_id(chunks, "active", "eligibility", "policy"),
            )
        )

    # 3. Exclusion clause cross-examination
    has_exclusion_kw = any(kw in lower_q for kw in _EXCLUSION_KEYWORDS)
    if not has_exclusion_kw and line_items:
        has_exclusion_kw = any(
            any(kw in str(getattr(it, "description", "")).lower() for kw in _EXCLUSION_KEYWORDS)
            for it in line_items
        )
    if (route and route.is_excluded_procedure) or has_exclusion_kw:
        findings.append(
            CriticFinding(
                severity="BLOCKER",
                rule_code="CRITIC-EXCLUSION-CLAUSE",
                explanation=(
                    "Claim references an excluded procedure/item (cosmetic, experimental, "
                    "dental, optical, or non-payable)."
                ),
                chunk_id=_find_matching_chunk_id(chunks, "exclusion", "excluded", "3.1"),
            )
        )

    # 4. Waiting-period edge cases
    if member is not None and route is not None:
        claim_dt = (
            date.fromisoformat(route.claim_date) if route.claim_date else date(2026, 6, 1)
        )
        days_active = (claim_dt - member.start_date).days

        if days_active < 30:
            if route.is_emergency_accident:
                findings.append(
                    CriticFinding(
                        severity="INFO",
                        rule_code="CRITIC-ACCIDENT-WAIVER",
                        explanation=(
                            f"Claim is within 30-day initial waiting period ({days_active} days), "
                            "but emergency accident waiver applies."
                        ),
                        chunk_id=_find_matching_chunk_id(chunks, "accident", "waiting", "2.1"),
                    )
                )
            else:
                findings.append(
                    CriticFinding(
                        severity="BLOCKER",
                        rule_code="CRITIC-INITIAL-WAIT-30D",
                        explanation=(
                            f"Claim falls within 30-day initial waiting period "
                            f"({days_active} days elapsed) without emergency accident waiver."
                        ),
                        chunk_id=_find_matching_chunk_id(chunks, "30-day", "waiting", "2.1"),
                    )
                )
        elif 30 <= days_active <= 35:
            findings.append(
                CriticFinding(
                    severity="WARNING",
                    rule_code="CRITIC-WAIT-BOUNDARY",
                    explanation=(
                        f"Claim submitted near 30-day initial waiting boundary "
                        f"({days_active} days elapsed); verify admission date records."
                    ),
                    chunk_id=_find_matching_chunk_id(chunks, "30-day", "waiting", "2.1"),
                )
            )

        if (route.is_pre_existing_related or route.is_disputed_ped) and days_active < 730:
            findings.append(
                CriticFinding(
                    severity="BLOCKER",
                    rule_code="CRITIC-PED-WAIT-24M",
                    explanation=(
                        f"Pre-existing disease (PED) claim within 24-month waiting period "
                        f"({days_active} days < 730 days)."
                    ),
                    chunk_id=_find_matching_chunk_id(chunks, "pre-existing", "ped", "2.2"),
                )
            )
        elif route.is_disputed_ped:
            findings.append(
                CriticFinding(
                    severity="BLOCKER",
                    rule_code="CRITIC-DISPUTED-PED",
                    explanation="Disputed pre-existing disease clause requires underwriter review.",
                    chunk_id=_find_matching_chunk_id(chunks, "pre-existing", "ped", "2.2"),
                )
            )

        if route.is_named_procedure and days_active < 365:
            findings.append(
                CriticFinding(
                    severity="BLOCKER",
                    rule_code="CRITIC-NAMED-PROC-12M",
                    explanation=(
                        f"Specific named procedure within 12-month waiting period "
                        f"({days_active} days < 365 days)."
                    ),
                    chunk_id=_find_matching_chunk_id(chunks, "named", "procedure", "2.3"),
                )
            )

    # 5. Sub-limit & sum-insured breaches
    if payout is not None:
        if payout.room_rent_disallowed_inr > 0:
            findings.append(
                CriticFinding(
                    severity="WARNING",
                    rule_code="CRITIC-SUBLIMIT-ROOM",
                    explanation=(
                        f"Room rent sub-limit breached: INR {payout.room_rent_disallowed_inr:,.2f} "
                        "disallowed."
                    ),
                    chunk_id=_find_matching_chunk_id(chunks, "room rent", "icu", "1.1"),
                )
            )
        if payout.sum_insured_cap_applied_inr > 0:
            findings.append(
                CriticFinding(
                    severity="WARNING",
                    rule_code="CRITIC-SUM-INSURED-CAP",
                    explanation=(
                        "Annual sum insured cap reached; "
                        f"INR {payout.sum_insured_cap_applied_inr:,.2f} capped."
                    ),
                    chunk_id=_find_matching_chunk_id(chunks, "sum insured", "1.1"),
                )
            )

    return findings
