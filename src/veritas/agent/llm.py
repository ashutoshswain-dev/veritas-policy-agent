from __future__ import annotations

import os
import re
from datetime import date
from typing import Any, Protocol

from veritas.agent.state import Citation, FinalAnswer, RelevanceGrade, RouteDecision
from veritas.ingestion.models import PolicyChunk
from veritas.retrieval.hybrid import tokenize_policy_text
from veritas.tools.models import ClaimType, PayoutBreakdown

_MEMBER_RE = re.compile(r"\b(MEM-\d+)\b", re.IGNORECASE)
_POLICY_RE = re.compile(r"\b(POL-[A-Z0-9]+)\b", re.IGNORECASE)
_LOOSE_MEMBER_RE = re.compile(r"\bmem[\s_-]*(\d+)\b", re.IGNORECASE)
_LOOSE_POLICY_RE = re.compile(r"\bpol[\s_-]*([a-z0-9]+)\b", re.IGNORECASE)

_TYPO_NORMALIZATIONS: dict[str, str] = {
    "wating": "waiting",
    "waitng": "waiting",
    "perod": "period",
    "perd": "period",
    "desease": "disease",
    "disese": "disease",
    "diseas": "disease",
    "exsting": "existing",
    "exisitng": "existing",
    "deductable": "deductible",
    "deductibl": "deductible",
    "deducton": "deduction",
    "deduciton": "deduction",
    "co-insurence": "coinsurance",
    "coinsurence": "coinsurance",
    "co-insuranc": "coinsurance",
    "adjudicat": "adjudicate",
    "adjudicte": "adjudicate",
    "cliam": "claim",
    "calim": "claim",
    "hosptl": "hospital",
    "hospitl": "hospital",
    "hosptial": "hospital",
    "exlusion": "exclusion",
    "excluson": "exclusion",
    "proportionat": "proportionate",
    "proportonate": "proportionate",
    "ransomwer": "ransomware",
    "ransomwar": "ransomware",
    "catarac": "cataract",
    "ambulnce": "ambulance",
    "emergncy": "emergency",
    "accidnt": "accident",
    "limt": "limit",
    "lmit": "limit",
    "rnt": "rent",
    "sumary": "summarize",
    "sumarize": "summarize",
    "explan": "explain",
    "simpl": "simple",
    "wrds": "words",
}
_TYPO_RE = re.compile(
    r"\b(" + "|".join(re.escape(k) for k in _TYPO_NORMALIZATIONS) + r")\b",
    re.IGNORECASE,
)


def normalize_insurance_text(text: str) -> str:
    """Normalize loose POL/MEM IDs and common insurance keyword typos."""
    normalized = _LOOSE_POLICY_RE.sub(lambda m: f"POL-{m.group(1).upper()}", text)
    normalized = _LOOSE_MEMBER_RE.sub(lambda m: f"MEM-{m.group(1)}", normalized)
    normalized = _TYPO_RE.sub(
        lambda m: _TYPO_NORMALIZATIONS.get(m.group(1).lower(), m.group(1)), normalized
    )
    return normalized
_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_AMOUNT_RE = re.compile(r"(?:inr|rs\.?|₹)\s*([0-9][0-9,]*(?:\.\d+)?)", re.IGNORECASE)
_ROOM_DAYS_RE = re.compile(r"(\d+)\s*(?:room\s*)?days?", re.IGNORECASE)
_ROOM_RATE_RE = re.compile(
    r"(?:at|rate(?:\s+of)?)\s*(?:inr|rs\.?|₹)?\s*([0-9][0-9,]*(?:\.\d+)?)\s*(?:/|per\s*)?day",
    re.IGNORECASE,
)
_DELAY_HOURS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:hours?|hrs?|h)\b", re.IGNORECASE)

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "cover", "does", "for",
    "from", "how", "i", "in", "is", "it", "me", "much", "my", "of", "on", "or",
    "policy", "the", "to", "under", "veritas", "what", "when", "with",
}

_SYNONYM_REWRITES: dict[str, str] = {
    "suitcase": "checked baggage loss reimbursement POL-309",
    "luggage": "checked baggage loss reimbursement POL-309",
    "crash": "emergency road traffic accident deductible waiver POL-204",
    "storm": "flight delayed 6 hours severe weather trip delay POL-309",
    "senior": "aged 60 co-payment 15% deductible POL-204",
    "elderly": "aged 60 co-payment 15% deductible POL-204",
}


_OVERVIEW_RESPONSE = (
    "Here is what I can help you with in the **Veritas Underwriter Workbench**:\n\n"
    "- **POL-204 — Veritas Health Shield:** Inpatient hospitalization up to INR 5,00,000, "
    "room rent caps (1% standard / 2% ICU), INR 5,000 deductible, 15% senior citizen co-pay, "
    "and 24-month pre-existing disease (PED) waiting periods.\n"
    "- **POL-309 — Horizon Travel Guard:** Trip delay reimbursement (over 6 hours), "
    "trip cancellation, checked baggage loss, and emergency overseas medical cover.\n"
    "- **POL-401 — DriveSafe Comprehensive Auto:** Zero-depreciation claims, engine protection, "
    "and 24/7 roadside assistance.\n"
    "- **POL-502 — HomeShield Property & Contents:** Fire & allied perils, burglary protection, "
    "and jewelry sub-limits.\n"
    "- **Deterministic Claim Adjudication & HITL:** Calculate exact payouts for members "
    "`MEM-1001` through `MEM-1004`—claims above INR 1,50,000 pause automatically for "
    "Underwriter Approve/Reject review.\n\n"
    "Ask about any specific clause (e.g., *\"What is the ICU limit in POL-204?\"*) "
    "or submit a claim!"
)

_META_PHRASES = (
    "explain me these",
    "explain these",
    "explain this",
    "what is this",
    "what are these",
    "what can you do",
    "how does this work",
    "how does it work",
    "how it works",
    "how do i use",
    "who are you",
    "tell me about",
    "overview",
    "list policies",
    "all policies",
    "summarize",
)

_GREETING_WORDS = {"hi", "hello", "hey", "greetings", "help", "start"}

_WELCOME_MESSAGE = (
    "Hello! I'm Veritas, your policy & claim adjudication assistant. "
    "I can answer grounded coverage questions or adjudicate claims across 4 active policies:\n"
    "- POL-204 — Veritas Health Shield (hospitalization, ICU, PED waiting periods, co-pay)\n"
    "- POL-309 — Horizon Travel Guard (trip delay, cancellation, baggage loss, overseas medical)\n"
    "- POL-401 — DriveSafe Comprehensive Auto (zero-depreciation, engine, roadside assist)\n"
    "- POL-502 — HomeShield Property & Contents (fire/perils, burglary, jewelry sub-limits)\n\n"
    "Try asking about any policy clause, or adjudicate a claim for MEM-1001 through MEM-1004."
)


class AgentLLM(Protocol):
    """Vendor-agnostic structured LLM interface for LangGraph nodes."""

    def route_query(
        self, query: str, history: list[dict[str, str]] | None = None
    ) -> RouteDecision: ...

    def grade_evidence(self, query: str, chunks: list[PolicyChunk]) -> RelevanceGrade: ...

    def chat_general(
        self,
        query: str,
        history: list[dict[str, str]] | None = None,
        available_policies: list[str] | None = None,
    ) -> FinalAnswer: ...

    def synthesize_answer(
        self,
        query: str,
        chunks: list[PolicyChunk],
        payout: PayoutBreakdown | None,
        history: list[dict[str, str]] | None = None,
    ) -> FinalAnswer: ...


def _parse_float(raw: str) -> float:
    return float(raw.replace(",", ""))


def _infer_claim_type(lower_q: str) -> ClaimType:
    if "delay" in lower_q:
        return "trip_delay"
    if "cancel" in lower_q:
        return "trip_cancellation"
    if "baggage" in lower_q or "suitcase" in lower_q or "luggage" in lower_q:
        return "baggage_loss"
    if "overseas" in lower_q or "evacuation" in lower_q:
        return "overseas_medical"
    return "hospitalization"


def _compact_chunk_cell(chunk: PolicyChunk, max_len: int = 160) -> str:
    clean_lines = [
        re.sub(r"^#{1,6}\s*", "", ln).strip()
        for ln in chunk.raw_text.splitlines()
        if ln.strip()
    ]
    body = " ".join(clean_lines).replace("|", "/")
    if len(body) > max_len:
        body = body[: max_len - 3].rstrip() + "..."
    return f"{body} (`{chunk.chunk_id}`)"


def _synthesize_comparison(doc_ids: list[str], chunks: list[PolicyChunk]) -> FinalAnswer:
    by_doc: dict[str, list[PolicyChunk]] = {doc_id: [] for doc_id in doc_ids}
    for chunk in chunks:
        if chunk.doc_id in by_doc and len(by_doc[chunk.doc_id]) < 3:
            by_doc[chunk.doc_id].append(chunk)

    max_rows = max((len(v) for v in by_doc.values()), default=0)
    header_cols = " | ".join(doc_ids)
    sep_cols = " | ".join("---" for _ in doc_ids)
    lines = [
        f"### Policy Comparison ({' vs '.join(doc_ids)})",
        "",
        f"| Clause / Dimension | {header_cols} | Citations |",
        f"| --- | {sep_cols} | --- |",
    ]
    used_chunks: list[PolicyChunk] = []
    for row_idx in range(max_rows):
        row_sections: list[str] = []
        row_cells: list[str] = []
        row_cites: list[str] = []
        for doc_id in doc_ids:
            doc_chunks = by_doc[doc_id]
            if row_idx < len(doc_chunks):
                ch = doc_chunks[row_idx]
                used_chunks.append(ch)
                row_sections.append(ch.section_path.replace("|", "/"))
                row_cells.append(_compact_chunk_cell(ch))
                row_cites.append(f"`{ch.chunk_id}`")
            else:
                row_cells.append("No matching clause retrieved")
        dimension = " / ".join(dict.fromkeys(row_sections)) or f"Clause {row_idx + 1}"
        lines.append(
            f"| **{dimension}** | {' | '.join(row_cells)} | {', '.join(row_cites)} |"
        )

    citations = [
        Citation(chunk_id=c.chunk_id, doc_id=c.doc_id, section_path=c.section_path)
        for c in used_chunks
    ]
    return FinalAnswer(
        answer="\n".join(lines),
        citations=citations,
        abstained=False,
    )


class DeterministicRuleLLM:
    """Zero-API-key deterministic agent brain for fast offline tests and CI."""

    def route_query(
        self, query: str, history: list[dict[str, str]] | None = None
    ) -> RouteDecision:
        cleaned = normalize_insurance_text(query.strip())
        lower_q = cleaned.lower()
        tokens = re.findall(r"[a-z]+", lower_q)
        if tokens and len(tokens) <= 3 and all(
            t in _GREETING_WORDS | {"there", "veritas", "good", "morning", "evening"}
            for t in tokens
        ) and any(t in _GREETING_WORDS for t in tokens):
            return RouteDecision(intent="clarify", clarification_question=_WELCOME_MESSAGE)
        if any(p in lower_q for p in _META_PHRASES) and not _POLICY_RE.search(cleaned):
            return RouteDecision(intent="clarify", clarification_question=_OVERVIEW_RESPONSE)
        prior_text = " ".join(
            m.get("content", "") for m in (history or [])[-8:] if m.get("content")
        )
        combined = f"{prior_text} {cleaned}".strip() if prior_text else cleaned

        if (
            len(cleaned.split()) < 3
            and not _MEMBER_RE.search(combined)
            and not _POLICY_RE.search(combined)
        ):
            return RouteDecision(
                intent="clarify",
                clarification_question=(
                    "Please specify a policy question (e.g., POL-204 room rent limit) "
                    "or provide a member ID (e.g., MEM-1001) and claim details to adjudicate."
                ),
            )

        member_match = _MEMBER_RE.search(cleaned) or _MEMBER_RE.search(prior_text)
        policy_match = _POLICY_RE.search(cleaned) or _POLICY_RE.search(prior_text)
        date_match = _DATE_RE.search(cleaned)
        room_days_match = _ROOM_DAYS_RE.search(cleaned)
        room_rate_match = _ROOM_RATE_RE.search(cleaned)
        delay_match = _DELAY_HOURS_RE.search(cleaned)

        amounts = [_parse_float(m.group(1)) for m in _AMOUNT_RE.finditer(cleaned)]
        room_rate = _parse_float(room_rate_match.group(1)) if room_rate_match else 0.0
        claimed_amount = amounts[0] if amounts else None

        if member_match and claimed_amount is not None:
            return RouteDecision(
                intent="claim_adjudication",
                policy_code=policy_match.group(1).upper() if policy_match else None,
                policy_codes=[policy_match.group(1).upper()] if policy_match else [],
                member_id=member_match.group(1).upper(),
                claim_date=date_match.group(1) if date_match else date(2026, 6, 1).isoformat(),
                claim_type=_infer_claim_type(lower_q),
                claimed_amount_inr=claimed_amount,
                room_days=int(room_days_match.group(1)) if room_days_match else 0,
                daily_room_rate_inr=room_rate,
                is_icu="icu" in lower_q,
                is_emergency_accident=("accident" in lower_q or "trauma" in lower_q),
                is_pre_existing_related=("pre-existing" in lower_q or "ped" in lower_q),
                is_disputed_ped="disputed" in lower_q,
                is_named_procedure=any(
                    w in lower_q for w in ("cataract", "hernia", "joint replacement", "sinusitis")
                ),
                is_excluded_procedure=any(
                    w in lower_q for w in ("cosmetic", "experimental", "dental", "optical")
                ),
                delay_hours=float(delay_match.group(1)) if delay_match else 0.0,
            )

        seen_policies: list[str] = []
        for match in _POLICY_RE.finditer(cleaned):
            code = match.group(1).upper()
            if code not in seen_policies:
                seen_policies.append(code)

        is_compare_phrase = any(
            kw in lower_q for kw in ("compare", "comparison", "difference", " vs ", "versus")
        )
        if is_compare_phrase and len(seen_policies) < 2 and prior_text:
            for match in _POLICY_RE.finditer(prior_text):
                code = match.group(1).upper()
                if code not in seen_policies:
                    seen_policies.append(code)

        if len(seen_policies) >= 2:
            return RouteDecision(
                intent="compare",
                policy_code=seen_policies[0],
                policy_codes=seen_policies,
                member_id=member_match.group(1).upper() if member_match else None,
            )

        single_policy = policy_match.group(1).upper() if policy_match else None
        return RouteDecision(
            intent="policy_qa",
            policy_code=single_policy,
            policy_codes=[single_policy] if single_policy else [],
            member_id=member_match.group(1).upper() if member_match else None,
        )

    def rewrite_followup_query(
        self, query: str, history: list[dict[str, str]] | None = None
    ) -> str:
        return query

    def grade_evidence(self, query: str, chunks: list[PolicyChunk]) -> RelevanceGrade:
        normalized_query = normalize_insurance_text(query)
        query_terms = {
            tok
            for tok in tokenize_policy_text(normalized_query)
            if tok not in _STOPWORDS and len(tok) > 1
        }
        if not chunks or not query_terms:
            return RelevanceGrade(
                is_relevant=False,
                reasoning="No policy chunks retrieved for grading.",
                rewritten_query=query,
            )

        best_overlap = 0
        for chunk in chunks:
            chunk_terms = set(tokenize_policy_text(chunk.text))
            overlap = len(query_terms & chunk_terms)
            best_overlap = max(best_overlap, overlap)

        required_overlap = 1 if len(query_terms) <= 2 else 2
        if best_overlap >= required_overlap:
            return RelevanceGrade(
                is_relevant=True,
                reasoning=f"Retrieved evidence shares {best_overlap} domain terms with query.",
            )

        rewritten = query
        lower_q = query.lower()
        for trigger, expansion in _SYNONYM_REWRITES.items():
            if trigger in lower_q:
                rewritten = expansion
                break

        return RelevanceGrade(
            is_relevant=False,
            reasoning=f"Insufficient lexical/domain overlap ({best_overlap} matching terms).",
            rewritten_query=rewritten,
        )

    def chat_general(
        self,
        query: str,
        history: list[dict[str, str]] | None = None,
        available_policies: list[str] | None = None,
    ) -> FinalAnswer:
        policies = ", ".join(available_policies or []) or "POL-204, POL-309, POL-401, POL-502"
        return FinalAnswer(
            answer=_OVERVIEW_RESPONSE,
            citations=[],
            abstained=False,
            suggested_followups=[
                f"Summarize key limits across {policies.split(',')[0].strip()}",
                "Explain deductible vs coinsurance in simple words",
                "Compare POL-204 and POL-309",
            ],
        )

    def synthesize_answer(
        self,
        query: str,
        chunks: list[PolicyChunk],
        payout: PayoutBreakdown | None,
        history: list[dict[str, str]] | None = None,
    ) -> FinalAnswer:
        citations = [
            Citation(chunk_id=c.chunk_id, doc_id=c.doc_id, section_path=c.section_path)
            for c in chunks[:2]
        ]

        if payout is not None:
            if not payout.eligible:
                answer = (
                    f"Claim under {payout.policy_code} is NOT eligible. "
                    f"Reason: {payout.denial_reason} "
                    f"Approved payout: INR 0.00."
                )
            else:
                answer = (
                    f"Claim under {payout.policy_code} is eligible. "
                    f"Claimed: INR {payout.claimed_amount_inr:,.2f}; "
                    f"Room rent disallowed: INR {payout.room_rent_disallowed_inr:,.2f}; "
                    f"Deductible: INR {payout.deductible_applied_inr:,.2f}; "
                    f"Co-pay: INR {payout.copay_applied_inr:,.2f}; "
                    f"Approved payout: INR {payout.approved_payout_inr:,.2f}."
                )
            if citations:
                tags = ", ".join(f"[{c.chunk_id}]" for c in citations)
                answer = f"{answer} Supporting clauses: {tags}."
            return FinalAnswer(
                answer=answer,
                citations=citations,
                abstained=False,
                requires_human_approval=payout.requires_human_approval,
                escalation_reasons=list(payout.escalation_reasons),
                approved_payout_inr=payout.approved_payout_inr,
            )

        if not chunks:
            return FinalAnswer(
                answer="I do not have sufficient policy evidence to answer this question.",
                citations=[],
                abstained=True,
            )

        distinct_docs: list[str] = []
        for c in chunks:
            if c.doc_id not in distinct_docs:
                distinct_docs.append(c.doc_id)

        lower_q = query.lower()
        is_compare = len(distinct_docs) >= 2 and (
            len(set(m.upper() for m in _POLICY_RE.findall(query))) >= 2
            or any(
                kw in lower_q for kw in ("compare", "comparison", "difference", " vs ", "versus")
            )
        )
        if is_compare:
            return _synthesize_comparison(distinct_docs, chunks)

        is_broad = any(
            kw in query.lower()
            for kw in (
                "all points", "summarize", "summary", "full policy", "everything", "cover all"
            )
        )
        selected = chunks[:6] if is_broad else chunks[:3]
        used_citations = [
            Citation(chunk_id=c.chunk_id, doc_id=c.doc_id, section_path=c.section_path)
            for c in selected
        ]
        sections: list[str] = []
        for c in selected:
            clean_lines = [
                re.sub(r"^#{1,6}\s*", "", ln).strip()
                for ln in c.raw_text.splitlines()
                if ln.strip()
            ]
            body = "\n".join(clean_lines)
            sections.append(f"**{c.section_path}** (`{c.chunk_id}`)\n{body}")
        return FinalAnswer(
            answer="\n\n---\n\n".join(sections),
            citations=used_citations,
            abstained=False,
        )


CONVERSATIONAL_STYLE_GUIDE = """\
Response Structure (REQUIRED for every non-abstained answer):
- **1. Direct Summary (1-2 sentences):** Always start with a crisp 1-2 sentence direct answer in
  everyday English (zero legal or actuarial jargon).
- **2. Scannable Bullet Points (3-6 bullets):** Always follow the opening summary with a blank line
  and clean Markdown bullet points (`- **Key Point:** Plain-English explanation with exact rupee
  amounts or percentages [DOC_ID::CHUNK_ID]`). Never omit bullet points or compress the entire
  answer into a single paragraph.
- **3. Plain-English Translation:** Translate any technical terms (like "proportionate deduction",
  "self-insured retention", "franchise deductible", "moratorium", or "sub-limit") into everyday
  words with simple rupee examples.
- **4. Natural Follow-Ups:** When the user asks a follow-up, challenge, or "what if" cross-question,
  answer the twist directly in 1-2 sentences first, then show bullet points for the updated rules
  and numbers that changed.
- **5. Silent Typo & Shorthand Tolerance:** Understand misspelled, phonetic, or grammatically
  broken queries effortlessly without ever correcting, mentioning, or commenting on the user's
  spelling or grammar.

Grounding & Citations:
- Every bullet point MUST end with exact inline `[DOC_ID::CHUNK_ID]` citation(s) (e.g.,
  `[POL-204::0002]`) without cluttering the middle of sentences, and every cited clause MUST be
  included in `citations`.
- Proactively flag any hidden traps, documentation requirements, or exceptions in the policy
  (e.g., FIR/MLC for Day-1 accident waivers, 24-hour notice for emergency waivers, 30-day
  survival for Critical Illness) as their own concise bullet point.
- Never invent numbers or cite chunk IDs not listed in the context. If a deterministic payout
  breakdown is provided, treat its numbers as authoritative.
- When comparing two or more policies, start with a 1-2 sentence direct takeaway, include a clean
  Markdown comparison table with exact `[DOC_ID::CHUNK_ID]` citations in every row, and add
  2-3 concise bullet points highlighting the practical differences.
"""


_BACKREF_CUES = (
    "as you said",
    "you mentioned",
    "earlier you",
    "go back to",
    "going back to",
    "from turn",
    "about the",
    "previous answer",
    "that calculation",
    "earlier answer",
    "back to what",
)
_TURN_REF_RE = re.compile(r"\bturn\s*#?\s*(\d+)\b", re.IGNORECASE)


def _pair_turns(history: list[dict[str, str]]) -> list[dict[str, Any]]:
    """Group sequential user/assistant messages into 1-indexed turns."""
    turns: list[dict[str, Any]] = []
    idx = 0
    turn_num = 1
    while idx < len(history):
        msg = history[idx]
        if not msg.get("content"):
            idx += 1
            continue
        if msg.get("role") == "user":
            user_msg = msg
            asst_msg = None
            if idx + 1 < len(history) and history[idx + 1].get("role") == "assistant":
                asst_msg = history[idx + 1]
                idx += 2
            else:
                idx += 1
            turns.append(
                {"turn_index": turn_num, "user": user_msg, "assistant": asst_msg}
            )
            turn_num += 1
        else:
            turns.append({"turn_index": turn_num, "user": None, "assistant": msg})
            turn_num += 1
            idx += 1
    return turns


def _extract_anchored_turns(
    history: list[dict[str, str]],
    current_query: str | None = None,
    quoted_turn: dict[str, Any] | None = None,
    recent_window: int = 10,
    max_anchored: int = 3,
) -> list[dict[str, Any]]:
    """Pin explicitly quoted turns and older turns matching back-reference cues."""
    turns = _pair_turns(history)
    if not turns:
        return []

    pinned: list[dict[str, Any]] = []
    seen_indices: set[int] = set()

    if quoted_turn:
        target_idx = quoted_turn.get("turn_index")
        excerpt = str(quoted_turn.get("excerpt", "")).strip().lower()
        for t in turns:
            if target_idx is not None and t["turn_index"] == int(target_idx):
                pinned.append(t)
                seen_indices.add(t["turn_index"])
                break
            asst_text = (t["assistant"] or {}).get("content", "").lower()
            if excerpt and excerpt in asst_text:
                pinned.append(t)
                seen_indices.add(t["turn_index"])
                break

    if current_query:
        lower_q = current_query.lower()
        explicit_refs = {int(m.group(1)) for m in _TURN_REF_RE.finditer(current_query)}
        has_backref = bool(explicit_refs) or any(cue in lower_q for cue in _BACKREF_CUES)

        if has_backref:
            keep_recent = min(recent_window, max(4, len(history) - 2))
            cutoff_msg_count = max(0, len(history) - keep_recent)
            # Determine which turns are older than recent_window
            older_turns: list[dict[str, Any]] = []
            msg_counter = 0
            for t in turns:
                step = (1 if t["user"] else 0) + (1 if t["assistant"] else 0)
                if msg_counter + step <= cutoff_msg_count or t["turn_index"] in explicit_refs:
                    older_turns.append(t)
                msg_counter += step

            q_terms = {
                tok
                for tok in tokenize_policy_text(current_query)
                if tok not in _STOPWORDS and len(tok) > 1
            }
            q_nums = set(re.findall(r"\b\d[\d,]*(?:\.\d+)?\b", current_query))
            scored: list[tuple[int, dict[str, Any]]] = []
            for t in older_turns:
                if t["turn_index"] in seen_indices:
                    continue
                combined_t = " ".join(
                    [
                        (t["user"] or {}).get("content", ""),
                        (t["assistant"] or {}).get("content", ""),
                    ]
                )
                score = 100 if t["turn_index"] in explicit_refs else 0
                t_terms = set(tokenize_policy_text(combined_t))
                score += len(q_terms & t_terms) * 2
                t_nums = set(re.findall(r"\b\d[\d,]*(?:\.\d+)?\b", combined_t))
                score += len(q_nums & t_nums) * 5
                if score > 0:
                    scored.append((score, t))

            scored.sort(key=lambda item: (-item[0], -item[1]["turn_index"]))
            for _, t in scored[: max(0, max_anchored - len(pinned))]:
                pinned.append(t)
                seen_indices.add(t["turn_index"])

    return pinned


def format_prolonged_history(
    history: list[dict[str, str]] | None,
    recent_window: int = 10,
    summarize_threshold: int = 8,
    max_chars_per_msg: int = 550,
    current_query: str | None = None,
    quoted_turn: dict[str, Any] | None = None,
) -> str:
    """Format prolonged thread history with turn numbers, anchored turns, and rolling summary."""
    if not history:
        return ""
    valid = [m for m in history if m.get("content")]
    if not valid:
        return ""

    turns = _pair_turns(valid)
    anchored = _extract_anchored_turns(
        valid,
        current_query=current_query,
        quoted_turn=quoted_turn,
        recent_window=recent_window,
    )

    sections: list[str] = []
    if anchored:
        pin_lines = ["PINNED REFERENCED TURN(S):"]
        for t in anchored:
            t_idx = t["turn_index"]
            if t["user"]:
                pin_lines.append(f"[Turn {t_idx}] user: {t['user']['content'][:600]}")
            if t["assistant"]:
                pin_lines.append(
                    f"[Turn {t_idx}] assistant: {t['assistant']['content'][:1200]}"
                )
        sections.append("\n".join(pin_lines))

    if len(valid) <= summarize_threshold:
        lines: list[str] = []
        for t in turns:
            t_idx = t["turn_index"]
            if t["user"]:
                lines.append(f"[Turn {t_idx}] user: {t['user']['content'][:max_chars_per_msg]}")
            if t["assistant"]:
                lines.append(
                    f"[Turn {t_idx}] assistant: {t['assistant']['content'][:max_chars_per_msg]}"
                )
        sections.append("\n".join(lines))
        return "\n\n".join(sections)

    keep_recent = min(recent_window, max(4, len(valid) - 2))
    earlier_msgs = valid[:-keep_recent]
    all_earlier_text = " ".join(m.get("content", "") for m in earlier_msgs)
    policies = sorted(set(m.upper() for m in _POLICY_RE.findall(all_earlier_text)))
    members = sorted(set(m.upper() for m in _MEMBER_RE.findall(all_earlier_text)))

    summary_lines = [f"Rolling summary of earlier turns ({len(earlier_msgs)} messages):"]
    if policies:
        summary_lines.append(f"  - Active policy codes discussed: {', '.join(policies)}")
    if members:
        summary_lines.append(f"  - Member IDs discussed: {', '.join(members)}")

    # Map turn index to earlier messages
    msg_pos = 0
    earlier_limit = len(earlier_msgs)
    recent_turn_lines: list[str] = []
    for t in turns:
        t_idx = t["turn_index"]
        u = t["user"]
        a = t["assistant"]
        step = (1 if u else 0) + (1 if a else 0)
        if msg_pos + step <= earlier_limit:
            if u:
                summary_lines.append(
                    f"  - [Turn {t_idx}] user: {' '.join(u['content'].split())[:130]}"
                )
            if a:
                summary_lines.append(
                    f"  - [Turn {t_idx}] assistant: {' '.join(a['content'].split())[:130]}"
                )
        else:
            if u:
                recent_turn_lines.append(
                    f"[Turn {t_idx}] user: {u['content'][:max_chars_per_msg]}"
                )
            if a:
                recent_turn_lines.append(
                    f"[Turn {t_idx}] assistant: {a['content'][:max_chars_per_msg]}"
                )
        msg_pos += step

    sections.append("\n".join(summary_lines))
    if recent_turn_lines:
        sections.append("Recent turns:\n" + "\n".join(recent_turn_lines))
    return "\n\n".join(sections)


def format_prior_conversations(prior_conversations: list[dict[str, str]] | None) -> str:
    """Format compact summaries of prior conversation threads for cross-thread recall."""
    if not prior_conversations:
        return ""
    lines = ["Previous conversation threads (for cross-thread recall):"]
    for item in prior_conversations[:5]:
        tid = item.get("thread_id", "prior")
        summary = item.get("summary", "").strip()
        if summary:
            lines.append(f"- [{tid}]: {summary[:600]}")
    return "\n".join(lines) if len(lines) > 1 else ""


class GeminiAgentLLM:
    """Real Gemini structured-output LLM adapter using the official google-genai SDK."""

    def __init__(
        self,
        model: str | None = None,
        api_key: str | None = None,
    ) -> None:
        from google import genai

        resolved_key = api_key or os.environ.get("GEMINI_API_KEY")
        if not resolved_key:
            raise ValueError("GEMINI_API_KEY must be set to use GeminiAgentLLM")
        self.model = model or os.environ.get("VERITAS_GEMINI_MODEL", "gemini-3.1-flash-lite")
        self._client = genai.Client(api_key=resolved_key)

    def _structured_call(self, prompt: str, schema: type) -> object:
        from google.genai import types

        response = self._client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.0,
                response_mime_type="application/json",
                response_schema=schema,
            ),
        )
        return schema.model_validate_json(response.text)

    def route_query(
        self,
        query: str,
        history: list[dict[str, str]] | None = None,
        prior_conversations: list[dict[str, str]] | None = None,
        quoted_turn: dict[str, Any] | None = None,
    ) -> RouteDecision:
        hist_block = format_prolonged_history(
            history,
            recent_window=10,
            summarize_threshold=8,
            current_query=query,
            quoted_turn=quoted_turn,
        )
        prior_block = format_prior_conversations(prior_conversations)
        ctx = f"Conversation history:\n{hist_block}\n\n" if hist_block else ""
        if prior_block:
            ctx += f"{prior_block}\n\n"
        prompt = (
            "You are a strict, context-aware insurance compliance router. Classify the user "
            "request into one of: 'general_chat', 'policy_qa', 'compare', 'claim_adjudication', "
            "'clarify', or 'out_of_scope'.\n"
            "ROUTING RULES:\n"
            "- 'general_chat': Greetings, small talk, capability questions ('Who are you?', "
            "'What can you do?'), and general conceptual insurance/underwriting questions not tied "
            "to a specific policy code (e.g., 'Explain deductible vs coinsurance in simple terms', "
            "'How does proportionate deduction work in general?').\n"
            "- 'policy_qa': Any question about a specific policy code (POL-204, POL-880, POL-950, "
            "etc.), uploaded PDF ('summarize this PDF', 'explain my uploaded document'), or "
            "follow-up / hypothetical 'what if' scenario on an active policy from history or prior "
            "conversation threads.\n"
            "- 'compare': Comparing two or more policies (populate policy_codes with every "
            "referenced policy code, including any active policy carried over from history or "
            "referenced from previous conversation threads).\n"
            "- 'claim_adjudication': ONLY when a member_id and claimed_amount_inr are provided.\n"
            "- 'out_of_scope': Non-insurance unsafe or completely unrelated requests.\n"
            "- 'clarify': ONLY when a policy-specific request is genuinely unidentifiable and "
            "cannot be answered as 'general_chat'.\n"
            "CRITICAL COREFERENCE & CROSS-THREAD RULES:\n"
            "- Inspect the full conversation history AND previous conversation threads to resolve "
            "pronouns and elliptical follow-ups (e.g., 'Wait, why?', 'What if it wasn't an "
            "accident?', 'Earlier in my previous chat we checked POL-880—how does that compare "
            "to POL-204?').\n"
            "- Inherit the active policy_code / policy_codes and member_id from prior turns or "
            "referenced previous threads whenever the user asks a follow-up.\n"
            "- Route follow-up cross-questions, simplification requests, challenges, and "
            "hypotheticals to 'policy_qa' (or 'compare' if comparing against another policy), "
            "NOT to 'clarify', whenever an active policy exists in history or prior threads.\n"
            "TYPO & SHORTHAND NORMALIZATION:\n"
            "- Silently interpret and normalize noisy, misspelled, phonetic, or grammatically "
            "broken user inputs (e.g., 'wht is the wating perod for pre exsting desease in pol "
            "204?', 'adjudicat hosptl cliam for mem1001', 'explan proportonate deducton in simpl "
            "wrds') into normalized policy_code ('POL-XXX'), member_id ('MEM-XXXX'), and accurate "
            "intent without ever commenting on spelling or grammar.\n"
            f"{ctx}User query: {query}"
        )
        return self._structured_call(prompt, RouteDecision)  # type: ignore[return-value]

    def rewrite_followup_query(
        self,
        query: str,
        history: list[dict[str, str]] | None = None,
        prior_conversations: list[dict[str, str]] | None = None,
        quoted_turn: dict[str, Any] | None = None,
    ) -> str:
        if not history and not prior_conversations and not quoted_turn:
            return query
        from google.genai import types

        hist_block = format_prolonged_history(
            history,
            recent_window=8,
            summarize_threshold=8,
            current_query=query,
            quoted_turn=quoted_turn,
        )
        prior_block = format_prior_conversations(prior_conversations)
        ctx = f"Conversation history:\n{hist_block}\n\n" if hist_block else ""
        if prior_block:
            ctx += f"{prior_block}\n\n"
        prompt = (
            "Rewrite the user's latest follow-up message into a clear, self-contained insurance "
            "policy search query using the conversation history and any referenced previous "
            "conversation threads so retrieval finds all relevant clauses (include any active "
            "policy codes like POL-880, POL-204, POL-309, scenario details, and hypothetical "
            "changes). Silently normalize any spelling mistakes, typos, phonetic spellings, or "
            "shorthand (e.g., 'pol 204' -> 'POL-204', 'wating perod' -> 'waiting period', "
            "'deductable' -> 'deductible') into clean canonical search terms. Keep it concise "
            "(1-2 sentences) and preserve the user's intent. Return ONLY the rewritten query "
            "text.\n\n"
            f"{ctx}Latest user message: {query}"
        )
        response = self._client.models.generate_content(
            model=self.model,
            contents=prompt,
            config=types.GenerateContentConfig(temperature=0.0),
        )
        rewritten = (getattr(response, "text", None) or "").strip()
        return rewritten or query

    def grade_evidence(self, query: str, chunks: list[PolicyChunk]) -> RelevanceGrade:
        context = "\n\n".join(f"[{c.chunk_id}] {c.text}" for c in chunks)
        prompt = (
            "Evaluate whether the retrieved policy clauses contain relevant policy rules, limits, "
            "waivers, or exclusions to address the user's question or hypothetical 'what if' "
            "scenario. Set is_relevant=true whenever the retrieved clauses cover the applicable "
            "policy rules (even for hypothetical scenarios). Only set is_relevant=false if the "
            "clauses are completely off-topic or from the wrong policy, and provide a concise "
            "rewritten_query using standard insurance terminology.\n"
            f"Query: {query}\n\nRetrieved clauses:\n{context}"
        )
        return self._structured_call(prompt, RelevanceGrade)  # type: ignore[return-value]

    def chat_general(
        self,
        query: str,
        history: list[dict[str, str]] | None = None,
        available_policies: list[str] | None = None,
        prior_conversations: list[dict[str, str]] | None = None,
        quoted_turn: dict[str, Any] | None = None,
    ) -> FinalAnswer:
        policies_str = ", ".join(available_policies or []) or "POL-204, POL-309, POL-401, POL-502"
        hist_block = format_prolonged_history(
            history,
            recent_window=10,
            summarize_threshold=8,
            current_query=query,
            quoted_turn=quoted_turn,
        )
        prior_block = format_prior_conversations(prior_conversations)
        hist_section = f"Conversation history:\n{hist_block}\n\n" if hist_block else ""
        if prior_block:
            hist_section += f"{prior_block}\n\n"
        prompt = (
            "You are Veritas, a warm, sharp AI insurance & underwriting assistant.\n"
            "Respond to the user's greeting, capability question, or general insurance concept "
            "question in clean Gemini/ChatGPT style:\n"
            "- Start with a clear 1-2 sentence direct answer in everyday English.\n"
            "- Follow with 3-5 clean Markdown bullet points (`- **Point:** ...`) where helpful "
            "(using simple examples for insurance concepts).\n"
            f"- Currently indexed policies in this session: {policies_str}.\n"
            "- Leave `citations` as an empty list `[]` and `abstained=false`.\n"
            "- Populate `suggested_followups` with 2-3 short, helpful next questions the user "
            "might click (e.g., asking about an indexed policy or comparing policies).\n"
            "- Understand any typos, shorthand, or broken grammar effortlessly without ever "
            "correcting, mentioning, or commenting on the user's spelling or grammar.\n\n"
            f"{hist_section}User message: {query}"
        )
        return self._structured_call(prompt, FinalAnswer)  # type: ignore[return-value]

    def synthesize_answer(
        self,
        query: str,
        chunks: list[PolicyChunk],
        payout: PayoutBreakdown | None,
        history: list[dict[str, str]] | None = None,
        prior_conversations: list[dict[str, str]] | None = None,
        quoted_turn: dict[str, Any] | None = None,
    ) -> FinalAnswer:
        context = "\n\n".join(
            f"[{c.chunk_id}] ({c.doc_id} | {c.section_path}): {c.raw_text}" for c in chunks
        )
        payout_json = payout.model_dump_json(indent=2) if payout else "None"
        hist_block = format_prolonged_history(
            history,
            recent_window=10,
            summarize_threshold=8,
            current_query=query,
            quoted_turn=quoted_turn,
        )
        prior_block = format_prior_conversations(prior_conversations)
        hist_section = f"Conversation history:\n{hist_block}\n\n" if hist_block else ""
        if prior_block:
            hist_section += f"{prior_block}\n\n"
        prompt = (
            "Answer the user strictly from the provided policy clauses and deterministic payout "
            "breakdown. If evidence is insufficient, set abstained=true.\n\n"
            f"{CONVERSATIONAL_STYLE_GUIDE}\n"
            "Also populate `suggested_followups` with 2-3 short, natural follow-up cross-questions "
            "(under 65 characters each, e.g., 'Break down the exact rupee math', "
            "'What if it was an emergency?', 'Compare this with POL-204') "
            "tailored to this answer.\n\n"
            f"{hist_section}"
            f"Current user query: {query}\n\nDeterministic payout breakdown:\n{payout_json}\n\n"
            f"Policy clauses:\n{context}"
        )
        return self._structured_call(prompt, FinalAnswer)  # type: ignore[return-value]
