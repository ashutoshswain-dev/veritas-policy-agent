from __future__ import annotations

import re
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from veritas.agent.state import Citation
from veritas.ingestion.chunker import extract_pdf_bytes
from veritas.tools.models import ClaimType, PayoutBreakdown

_MEMBER_RE = re.compile(r"\b(MEM-\d+)\b", re.IGNORECASE)
_POLICY_RE = re.compile(r"\b(POL-[A-Z0-9]+)\b", re.IGNORECASE)
_LABELED_DATE_RE = re.compile(
    r"(?:Admission|Incident|Claim|Service|Discharge)\s*Date\s*[:\-]?\s*(\d{4}-\d{2}-\d{2})",
    re.IGNORECASE,
)
_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_TOTAL_RE = re.compile(
    r"(?:Total\s*(?:Billed|Claimed|Invoice|Charges)?\s*(?:Amount)?|Grand\s*Total|Bill\s*Total)"
    r"\s*[:\-]?\s*(?:INR|Rs\.?|₹)?\s*([0-9][0-9,]*(?:\.\d+)?)",
    re.IGNORECASE,
)
_ROOM_DAYS_LABELED_RE = re.compile(
    r"Room\s*Days\s*[:\-]?\s*(\d+)",
    re.IGNORECASE,
)
_ROOM_DAYS_INLINE_RE = re.compile(
    r"(\d+)\s*(?:room\s*)?(?:days?|nights?)\b",
    re.IGNORECASE,
)
_ROOM_RATE_LABELED_RE = re.compile(
    r"Room\s*Rate(?:\s*/\s*Day|\s*per\s*day)?\s*[:\-]?\s*(?:INR|Rs\.?|₹)?\s*([0-9][0-9,]*(?:\.\d+)?)",
    re.IGNORECASE,
)
_ROOM_RATE_INLINE_RE = re.compile(
    r"(?:@|at|rate(?:\s+of)?)\s*(?:INR|Rs\.?|₹)?\s*([0-9][0-9,]*(?:\.\d+)?)\s*(?:/|per\s*)?day",
    re.IGNORECASE,
)
_ROOM_CATEGORY_RE = re.compile(
    r"Room\s*(?:Category|Type)\s*[:\-]?\s*([A-Za-z0-9\s/_-]+)",
    re.IGNORECASE,
)
_CURRENCY_RE = re.compile(r"(?:INR|Rs\.?|₹)\s*([0-9][0-9,]*(?:\.\d+)?)", re.IGNORECASE)
_LINE_ITEM_RE = re.compile(
    r"^(?:[-*•]|\d+[.)])?\s*([A-Za-z][A-Za-z0-9\s,&()/+-]{2,80}?)\s*(?:[:\-–]|—)\s*"
    r"(?:INR|Rs\.?|₹)\s*([0-9][0-9,]*(?:\.\d+)?)\s*$",
    re.IGNORECASE,
)
_DELAY_HOURS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:hours?|hrs?|h)\b", re.IGNORECASE)

_SUMMARY_PREFIXES = (
    "total",
    "grand total",
    "bill total",
    "subtotal",
    "sub-total",
    "net payable",
    "amount billed",
    "room rate",
)


class ClaimLineItem(BaseModel):
    description: str
    category: Literal["room", "icu", "procedure", "pharmacy", "diagnostics", "general"] = "general"
    amount_inr: float = Field(..., ge=0.0)


class ParsedClaimBill(BaseModel):
    member_id: str | None = None
    policy_code: str | None = None
    claim_date: date = Field(default_factory=lambda: date(2026, 6, 1))
    claim_type: ClaimType = "hospitalization"
    room_category: Literal["standard", "icu", "none"] = "none"
    room_days: int = 0
    daily_room_rate_inr: float = 0.0
    total_billed_inr: float = Field(..., gt=0.0)
    line_items: list[ClaimLineItem] = Field(default_factory=list)
    is_icu: bool = False
    is_emergency_accident: bool = False
    is_pre_existing_related: bool = False
    is_disputed_ped: bool = False
    is_named_procedure: bool = False
    is_excluded_procedure: bool = False
    delay_hours: float = 0.0
    raw_text: str = ""


def _parse_float(raw: str) -> float:
    return float(raw.replace(",", ""))


def _classify_item_category(
    description: str,
) -> Literal["room", "icu", "procedure", "pharmacy", "diagnostics", "general"]:
    lower = description.lower()
    if "icu" in lower or "intensive care" in lower:
        return "icu"
    if "room" in lower or "ward" in lower or "bed" in lower or "accommodation" in lower:
        return "room"
    if any(
        w in lower for w in ("surgery", "surgeon", "ot ", "operation", "anesthesia", "procedure")
    ):
        return "procedure"
    if any(w in lower for w in ("pharmacy", "medicine", "drug", "consumable")):
        return "pharmacy"
    if any(w in lower for w in ("lab", "diagnostic", "scan", "mri", "ct ", "x-ray", "blood")):
        return "diagnostics"
    return "general"


def _infer_claim_type(lower_text: str) -> ClaimType:
    if "delay" in lower_text:
        return "trip_delay"
    if "cancel" in lower_text:
        return "trip_cancellation"
    if "baggage" in lower_text or "suitcase" in lower_text or "luggage" in lower_text:
        return "baggage_loss"
    if "overseas" in lower_text or "evacuation" in lower_text:
        return "overseas_medical"
    return "hospitalization"


def parse_claim_bill_text(raw_text: str) -> ParsedClaimBill:
    """Deterministically parse structured claim-bill fields and line items from text."""
    cleaned = raw_text.strip()
    if not cleaned:
        raise ValueError("Claim bill text is empty.")

    lower = cleaned.lower()
    member_match = _MEMBER_RE.search(cleaned)
    policy_match = _POLICY_RE.search(cleaned)
    labeled_date_match = _LABELED_DATE_RE.search(cleaned)
    date_match = labeled_date_match or _DATE_RE.search(cleaned)

    claim_date = date(2026, 6, 1)
    if date_match:
        try:
            claim_date = date.fromisoformat(date_match.group(1))
        except ValueError:
            claim_date = date(2026, 6, 1)

    line_items: list[ClaimLineItem] = []
    for raw_line in cleaned.splitlines():
        line = re.sub(r"^#{1,6}\s*", "", raw_line).strip()
        if not line:
            continue
        match = _LINE_ITEM_RE.match(line)
        if not match:
            continue
        desc = match.group(1).strip()
        if desc.lower().startswith(_SUMMARY_PREFIXES):
            continue
        amount = _parse_float(match.group(2))
        if amount <= 0:
            continue
        line_items.append(
            ClaimLineItem(
                description=desc,
                category=_classify_item_category(desc),
                amount_inr=amount,
            )
        )

    days_match = _ROOM_DAYS_LABELED_RE.search(cleaned) or _ROOM_DAYS_INLINE_RE.search(cleaned)
    room_days = int(days_match.group(1)) if days_match else 0

    rate_match = _ROOM_RATE_LABELED_RE.search(cleaned) or _ROOM_RATE_INLINE_RE.search(cleaned)
    daily_rate = _parse_float(rate_match.group(1)) if rate_match else 0.0

    cat_match = _ROOM_CATEGORY_RE.search(cleaned)
    cat_hint = cat_match.group(1).lower() if cat_match else ""
    has_icu_item = any(item.category == "icu" for item in line_items)
    has_room_item = any(item.category in {"room", "icu"} for item in line_items)
    is_icu = "icu" in cat_hint or "intensive care" in cat_hint or has_icu_item or "icu" in lower

    room_category: Literal["standard", "icu", "none"] = "none"
    if is_icu and (room_days > 0 or has_icu_item or "icu" in cat_hint):
        room_category = "icu"
    elif (
        room_days > 0
        or has_room_item
        or any(w in cat_hint for w in ("standard", "private", "ward"))
    ):
        room_category = "standard"

    if room_days > 0 and daily_rate == 0.0:
        room_total = sum(
            item.amount_inr for item in line_items if item.category in {"room", "icu"}
        )
        if room_total > 0:
            daily_rate = round(room_total / room_days, 2)

    total_match = _TOTAL_RE.search(cleaned)
    if total_match:
        total_billed = _parse_float(total_match.group(1))
    elif line_items:
        total_billed = round(sum(item.amount_inr for item in line_items), 2)
    else:
        all_amounts = [_parse_float(m.group(1)) for m in _CURRENCY_RE.finditer(cleaned)]
        total_billed = max(all_amounts) if all_amounts else 0.0

    if total_billed <= 0:
        raise ValueError("Could not extract a positive total billed amount from the claim bill.")

    delay_match = _DELAY_HOURS_RE.search(cleaned)

    return ParsedClaimBill(
        member_id=member_match.group(1).upper() if member_match else None,
        policy_code=policy_match.group(1).upper() if policy_match else None,
        claim_date=claim_date,
        claim_type=_infer_claim_type(lower),
        room_category=room_category,
        room_days=room_days,
        daily_room_rate_inr=daily_rate,
        total_billed_inr=total_billed,
        line_items=line_items,
        is_icu=is_icu,
        is_emergency_accident=("accident" in lower or "trauma" in lower or "emergency" in lower),
        is_pre_existing_related=("pre-existing" in lower or "ped" in lower),
        is_disputed_ped="disputed" in lower,
        is_named_procedure=any(
            w in lower for w in ("cataract", "hernia", "joint replacement", "sinusitis")
        ),
        is_excluded_procedure=any(
            w in lower for w in ("cosmetic", "experimental", "dental", "optical")
        ),
        delay_hours=float(delay_match.group(1)) if delay_match else 0.0,
        raw_text=cleaned,
    )


_CLAIM_BILL_VISION_PROMPT = (
    "Extract all fields and itemized charges from this scanned hospital invoice or claim bill "
    "as plain text lines using this format:\n"
    "Member ID: <MEM-XXXX if present>\n"
    "Policy Code: <POL-XXX if present>\n"
    "Admission Date: <YYYY-MM-DD>\n"
    "Room Category: <Standard|ICU>\n"
    "Room Days: <integer>\n"
    "Room Rate/Day: INR <amount>\n"
    "<Item description>: INR <amount>\n"
    "Total Billed Amount: INR <amount>"
)


def parse_claim_bill_pdf_bytes(pdf_bytes: bytes) -> ParsedClaimBill:
    """Extract text from a claim-bill PDF (with vision fallback) and parse line items."""
    extracted_text = extract_pdf_bytes(pdf_bytes, vision_prompt=_CLAIM_BILL_VISION_PROMPT)
    return parse_claim_bill_text(extracted_text)


def format_deduction_ledger_markdown(
    parsed: ParsedClaimBill,
    payout: PayoutBreakdown,
    citations: list[Citation],
) -> str:
    """Render an underwriter-ready Markdown deduction ledger from a parsed bill & payout."""
    lines: list[str] = [
        f"### Claim Bill Adjudication Ledger ({payout.policy_code})",
        "",
        f"- **Member ID:** `{parsed.member_id or 'N/A'}` | "
        f"**Claim Date:** `{parsed.claim_date.isoformat()}` | "
        f"**Room:** `{parsed.room_category.upper()}` "
        f"({parsed.room_days} days @ INR {parsed.daily_room_rate_inr:,.2f}/day)",
        "",
    ]

    if parsed.line_items:
        lines.extend(
            [
                "| Extracted Line Item | Category | Amount (INR) |",
                "| --- | --- | --- |",
            ]
        )
        for item in parsed.line_items:
            desc = item.description.replace("|", "/")
            lines.append(f"| {desc} | {item.category} | INR {item.amount_inr:,.2f} |")
        lines.append("")

    status_badge = (
        "ELIGIBLE" if payout.eligible else f"DENIED ({payout.denial_reason or 'Ineligible'})"
    )
    hitl_flag = "YES — Escalated to Underwriter" if payout.requires_human_approval else "No"
    lines.extend(
        [
            "| Deduction Ledger Item | Amount (INR) |",
            "| --- | --- |",
            f"| **Billed Amount** | INR {payout.claimed_amount_inr:,.2f} |",
            f"| Room Rent Disallowance | - INR {payout.room_rent_disallowed_inr:,.2f} |",
            f"| Deductible Applied | - INR {payout.deductible_applied_inr:,.2f} |",
            f"| Co-Pay Applied | - INR {payout.copay_applied_inr:,.2f} |",
            f"| Sum Insured Cap Applied | - INR {payout.sum_insured_cap_applied_inr:,.2f} |",
            f"| **Net Approved Payout** | **INR {payout.approved_payout_inr:,.2f}** |",
            f"| **Eligibility / HITL Flag** | {status_badge} / {hitl_flag} |",
        ]
    )

    if payout.applied_rules:
        lines.append("")
        lines.append("**Applied Policy Rules:** " + "; ".join(payout.applied_rules))

    if citations:
        cite_tags = ", ".join(f"`{c.chunk_id}` ({c.section_path})" for c in citations)
        lines.append("")
        lines.append(f"**Cited Policy Sections:** {cite_tags}")

    return "\n".join(lines)
