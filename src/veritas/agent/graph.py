from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path
from typing import Any, Literal

from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from veritas.agent.critic import run_exclusion_critic
from veritas.agent.llm import AgentLLM, GeminiAgentLLM
from veritas.agent.state import AgentState, CriticFinding, FinalAnswer
from veritas.retrieval.hybrid import HybridRetriever
from veritas.tools.calculator import calculate_claim_payout
from veritas.tools.db import PolicyDatabase
from veritas.tools.mcp_client import MCPToolRunner
from veritas.tools.mcp_server import create_mcp_server
from veritas.tools.models import PayoutCalculationRequest

_ALLOWED_MSGPACK_MODULES = [
    ("veritas.agent.state", "RouteDecision"),
    ("veritas.agent.state", "Citation"),
    ("veritas.agent.state", "CriticFinding"),
    ("veritas.agent.state", "FinalAnswer"),
    ("veritas.ingestion.models", "PolicyChunk"),
    ("veritas.tools.models", "MemberPolicyRecord"),
    ("veritas.tools.models", "PayoutBreakdown"),
]


def _create_checkpoint_serde() -> JsonPlusSerializer:
    return JsonPlusSerializer(allowed_msgpack_modules=_ALLOWED_MSGPACK_MODULES)


def create_sqlite_checkpointer(db_path: Path | str) -> tuple[SqliteSaver, sqlite3.Connection]:
    """Create and initialize a persistent SQLite checkpointer for LangGraph threads."""
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    saver = SqliteSaver(conn, serde=_create_checkpoint_serde())
    saver.setup()
    return saver, conn


def _is_generative_llm(llm_obj: Any) -> bool:
    """Return True when the active LLM (or primary behind a wrapper) is GeminiAgentLLM."""
    if isinstance(llm_obj, GeminiAgentLLM):
        return True
    primary = getattr(llm_obj, "primary", None)
    return isinstance(primary, GeminiAgentLLM)


def build_policy_agent_graph(
    retriever: HybridRetriever,
    db: PolicyDatabase,
    llm: AgentLLM,
    max_rewrites: int = 2,
    checkpointer: Any | None = None,
    mcp_runner: MCPToolRunner | None = None,
    holistic_doc_context: bool | None = None,
) -> Any:
    """Compile the stateful, cyclic LangGraph policy adjudication workflow with HITL interrupt."""
    tool_runner = mcp_runner or MCPToolRunner(create_mcp_server(db))
    use_holistic_doc = (
        _is_generative_llm(llm) if holistic_doc_context is None else holistic_doc_context
    )

    def router_node(state: AgentState) -> dict[str, Any]:
        query = state["query"]
        prior_messages = list(state.get("messages", []))
        prior_convs = list(state.get("prior_conversations", []))
        quoted_turn = state.get("quoted_turn")
        try:
            route = llm.route_query(
                query,
                history=prior_messages,
                prior_conversations=prior_convs,
                quoted_turn=quoted_turn,
            )
        except TypeError:
            try:
                route = llm.route_query(
                    query, history=prior_messages, prior_conversations=prior_convs
                )
            except TypeError:
                try:
                    route = llm.route_query(query, history=prior_messages)
                except TypeError:
                    route = llm.route_query(query)
        active_query = query
        if (prior_messages or prior_convs or quoted_turn) and route.intent in (
            "policy_qa",
            "compare",
        ):
            rewrite_fn = getattr(llm, "rewrite_followup_query", None)
            if callable(rewrite_fn):
                try:
                    active_query = (
                        rewrite_fn(
                            query,
                            history=prior_messages,
                            prior_conversations=prior_convs,
                            quoted_turn=quoted_turn,
                        )
                        or query
                    )
                except TypeError:
                    try:
                        active_query = (
                            rewrite_fn(
                                query, history=prior_messages, prior_conversations=prior_convs
                            )
                            or query
                        )
                    except TypeError:
                        active_query = rewrite_fn(query, history=prior_messages) or query
        updated_messages = prior_messages + [{"role": "user", "content": query}]
        trace = list(state.get("trace", [])) + ["router"]
        return {
            "active_query": active_query,
            "messages": updated_messages,
            "route": route,
            "rewrite_count": 0,
            "max_rewrites": state.get("max_rewrites", max_rewrites),
            "trace": trace,
        }

    def clarify_node(state: AgentState) -> dict[str, Any]:
        route = state.get("route")
        question = (
            route.clarification_question
            if route and route.clarification_question
            else "Could you clarify your policy question or provide a member ID and claim amount?"
        )
        trace = list(state.get("trace", [])) + ["clarify"]
        return {
            "final_answer": FinalAnswer(answer=question, citations=[], abstained=True),
            "trace": trace,
        }

    def general_chat_node(state: AgentState) -> dict[str, Any]:
        query = state["query"]
        prior_history = list(state.get("messages", []))[:-1]
        prior_convs = list(state.get("prior_conversations", []))
        quoted_turn = state.get("quoted_turn")
        available_policies = sorted({c.doc_id for c in retriever.chunks})
        chat_fn = getattr(llm, "chat_general", None)
        if callable(chat_fn):
            try:
                reply = chat_fn(
                    query,
                    history=prior_history,
                    available_policies=available_policies,
                    prior_conversations=prior_convs,
                    quoted_turn=quoted_turn,
                )
            except TypeError:
                try:
                    reply = chat_fn(
                        query,
                        history=prior_history,
                        available_policies=available_policies,
                        prior_conversations=prior_convs,
                    )
                except TypeError:
                    reply = chat_fn(
                        query,
                        history=prior_history,
                        available_policies=available_policies,
                    )
        else:
            reply = llm.synthesize_answer(query=query, chunks=[], payout=None)
        messages = list(state.get("messages", [])) + [
            {"role": "assistant", "content": reply.answer}
        ]
        trace = list(state.get("trace", [])) + ["general_chat"]
        return {
            "final_answer": reply,
            "messages": messages,
            "trace": trace,
        }

    def mcp_tools_node(state: AgentState) -> dict[str, Any]:
        route = state["route"]
        trace = list(state.get("trace", [])) + ["mcp_tools"]
        if route is None or not route.member_id:
            return {"trace": trace}

        member = tool_runner.lookup_member_policy(route.member_id)
        if member is None:
            return {
                "member_policy": None,
                "payout_breakdown": None,
                "trace": trace,
            }

        updated_route = route.model_copy(update={"policy_code": member.policy_code})
        payout = None
        if route.claimed_amount_inr is not None and route.claim_type is not None:
            claim_dt = (
                date.fromisoformat(route.claim_date)
                if route.claim_date
                else date(2026, 6, 1)
            )
            req = PayoutCalculationRequest(
                member_id=member.member_id,
                claim_date=claim_dt,
                claim_type=route.claim_type,
                claimed_amount_inr=route.claimed_amount_inr,
                room_days=route.room_days,
                daily_room_rate_inr=route.daily_room_rate_inr,
                is_icu=route.is_icu,
                is_emergency_accident=route.is_emergency_accident,
                is_pre_existing_related=route.is_pre_existing_related,
                is_disputed_ped=route.is_disputed_ped,
                is_named_procedure=route.is_named_procedure,
                is_excluded_procedure=route.is_excluded_procedure,
                delay_hours=route.delay_hours,
            )
            payout = tool_runner.calculate_policy_payout(
                member_id=req.member_id,
                claim_date=req.claim_date.isoformat(),
                claim_type=req.claim_type,
                claimed_amount_inr=req.claimed_amount_inr,
                room_days=req.room_days,
                daily_room_rate_inr=req.daily_room_rate_inr,
                is_icu=req.is_icu,
                is_emergency_accident=req.is_emergency_accident,
                is_pre_existing_related=req.is_pre_existing_related,
                is_disputed_ped=req.is_disputed_ped,
                is_named_procedure=req.is_named_procedure,
                is_excluded_procedure=req.is_excluded_procedure,
                delay_hours=req.delay_hours,
            )
            if payout is None:
                payout = calculate_claim_payout(member, req)

        return {
            "route": updated_route,
            "member_policy": member,
            "payout_breakdown": payout,
            "trace": trace,
        }

    def retrieve_node(state: AgentState) -> dict[str, Any]:
        route = state.get("route")
        query = state["active_query"]
        if route and route.intent == "compare" and len(route.policy_codes) >= 2:
            compare_k = 8 if use_holistic_doc else 3
            per_policy_results = [
                retriever.search(query=query, top_k=compare_k, doc_id=code)
                for code in route.policy_codes
            ]
            interleaved = []
            seen_ids: set[str] = set()
            max_len = max((len(r) for r in per_policy_results), default=0)
            for idx in range(max_len):
                for group in per_policy_results:
                    if idx < len(group) and group[idx].chunk.chunk_id not in seen_ids:
                        seen_ids.add(group[idx].chunk.chunk_id)
                        interleaved.append(group[idx])
            results = interleaved
        else:
            doc_filter = route.policy_code if route else None
            is_broad = any(
                k in query.lower()
                for k in ("all points", "summarize", "summary", "full policy", "cover all")
            )
            results = retriever.search(
                query=query,
                top_k=10 if is_broad else 8,
                doc_id=doc_filter,
            )
            chunks_out = [r.chunk for r in results]
            scores_out = [r.rrf_score for r in results]
            if use_holistic_doc and doc_filter:
                max_chunks = 40
                max_chars = 25000
                seen_ids = {c.chunk_id for c in chunks_out}
                total_chars = sum(len(c.raw_text) for c in chunks_out)
                for doc_chunk in retriever.chunks:
                    if doc_chunk.doc_id != doc_filter or doc_chunk.chunk_id in seen_ids:
                        continue
                    if (
                        len(chunks_out) >= max_chunks
                        or total_chars + len(doc_chunk.raw_text) > max_chars
                    ):
                        break
                    chunks_out.append(doc_chunk)
                    scores_out.append(0.0)
                    seen_ids.add(doc_chunk.chunk_id)
                    total_chars += len(doc_chunk.raw_text)
            trace = list(state.get("trace", [])) + ["retrieve"]
            return {
                "retrieved_chunks": chunks_out,
                "retrieval_scores": scores_out,
                "trace": trace,
            }
        trace = list(state.get("trace", [])) + ["retrieve"]
        return {
            "retrieved_chunks": [r.chunk for r in results],
            "retrieval_scores": [r.rrf_score for r in results],
            "trace": trace,
        }

    def grade_evidence_node(state: AgentState) -> dict[str, Any]:
        grade = llm.grade_evidence(
            query=state["active_query"],
            chunks=state.get("retrieved_chunks", []),
        )
        trace = list(state.get("trace", [])) + ["grade_evidence"]
        updates: dict[str, Any] = {
            "evidence_relevant": grade.is_relevant,
            "grade_reasoning": grade.reasoning,
            "trace": trace,
        }
        if not grade.is_relevant and grade.rewritten_query:
            updates["active_query"] = grade.rewritten_query
        return updates

    def rewrite_query_node(state: AgentState) -> dict[str, Any]:
        next_count = state.get("rewrite_count", 0) + 1
        trace = list(state.get("trace", [])) + ["rewrite_query"]
        return {
            "rewrite_count": next_count,
            "trace": trace,
        }

    def abstain_node(state: AgentState) -> dict[str, Any]:
        trace = list(state.get("trace", [])) + ["abstain"]
        return {
            "final_answer": FinalAnswer(
                answer=(
                    "I do not have sufficient grounded policy evidence to answer this request "
                    "accurately after multiple retrieval attempts."
                ),
                citations=[],
                abstained=True,
            ),
            "trace": trace,
        }

    def exclusion_critic_node(state: AgentState) -> dict[str, Any]:
        findings = run_exclusion_critic(
            route=state.get("route"),
            member=state.get("member_policy"),
            payout=state.get("payout_breakdown"),
            chunks=state.get("retrieved_chunks", []),
            query=state.get("query", ""),
        )
        trace = list(state.get("trace", [])) + ["exclusion_critic"]
        return {
            "critic_findings": findings,
            "trace": trace,
        }

    def synthesize_node(state: AgentState) -> dict[str, Any]:
        chunks = state.get("retrieved_chunks", [])
        payout = state.get("payout_breakdown")
        critic_findings: list[CriticFinding] = list(state.get("critic_findings", []))
        prior_history = list(state.get("messages", []))[:-1]
        prior_convs = list(state.get("prior_conversations", []))
        quoted_turn = state.get("quoted_turn")
        try:
            draft = llm.synthesize_answer(
                query=state["query"],
                chunks=chunks,
                payout=payout,
                history=prior_history,
                prior_conversations=prior_convs,
                quoted_turn=quoted_turn,
            )
        except TypeError:
            try:
                draft = llm.synthesize_answer(
                    query=state["query"],
                    chunks=chunks,
                    payout=payout,
                    history=prior_history,
                    prior_conversations=prior_convs,
                )
            except TypeError:
                try:
                    draft = llm.synthesize_answer(
                        query=state["query"],
                        chunks=chunks,
                        payout=payout,
                        history=prior_history,
                    )
                except TypeError:
                    draft = llm.synthesize_answer(
                        query=state["query"],
                        chunks=chunks,
                        payout=payout,
                    )

        valid_chunk_ids = {c.chunk_id for c in chunks}
        verified_citations = [c for c in draft.citations if c.chunk_id in valid_chunk_ids]

        requires_hitl = draft.requires_human_approval
        escalation_reasons = list(draft.escalation_reasons)
        approved_payout = draft.approved_payout_inr

        if payout is not None:
            approved_payout = payout.approved_payout_inr
            if payout.requires_human_approval:
                requires_hitl = True
                for reason in payout.escalation_reasons:
                    if reason not in escalation_reasons:
                        escalation_reasons.append(reason)

        is_eligible_or_uncalculated = payout is None or payout.eligible
        for finding in critic_findings:
            if finding.severity == "BLOCKER" and is_eligible_or_uncalculated:
                requires_hitl = True
                msg = f"[{finding.rule_code}] {finding.explanation}"
                if msg not in escalation_reasons:
                    escalation_reasons.append(msg)

        answer_text = draft.answer
        if critic_findings:
            critic_lines = [
                f"- **[{f.severity}] `{f.rule_code}`:** {f.explanation}"
                + (f" (`{f.chunk_id}`)" if f.chunk_id else "")
                for f in critic_findings
            ]
            answer_text = f"{answer_text}\n\n**Critic Findings:**\n" + "\n".join(critic_lines)

        review_status: Literal["NOT_REQUIRED", "PENDING"] = (
            "PENDING" if requires_hitl else "NOT_REQUIRED"
        )

        verified = draft.model_copy(
            update={
                "answer": answer_text,
                "citations": verified_citations,
                "requires_human_approval": requires_hitl,
                "escalation_reasons": escalation_reasons,
                "approved_payout_inr": approved_payout,
                "human_review_status": review_status,
                "critic_findings": critic_findings,
            }
        )
        messages = list(state.get("messages", [])) + [
            {"role": "assistant", "content": verified.answer}
        ]
        trace = list(state.get("trace", [])) + ["synthesize"]
        return {
            "final_answer": verified,
            "messages": messages,
            "trace": trace,
        }

    def human_review_node(state: AgentState) -> dict[str, Any]:
        final = state["final_answer"]
        if final is None:
            raise ValueError("human_review_node invoked without a synthesized final_answer")

        decision = interrupt(
            {
                "action": "underwriter_approval_required",
                "approved_payout_inr": final.approved_payout_inr,
                "escalation_reasons": final.escalation_reasons,
                "proposed_answer": final.answer,
            }
        )

        approved = bool(decision.get("approved", False))
        reviewer = str(decision.get("reviewer", "Underwriter"))
        notes = str(decision.get("notes", "")).strip()
        status: Literal["APPROVED", "REJECTED"] = "APPROVED" if approved else "REJECTED"
        final_payout = final.approved_payout_inr if approved else 0.0

        note_clause = f" — {notes}" if notes else ""
        updated_final = final.model_copy(
            update={
                "answer": f"{final.answer} [Human review: {status} by {reviewer}{note_clause}]",
                "approved_payout_inr": final_payout,
                "human_review_status": status,
                "reviewer": reviewer,
                "reviewer_notes": notes or None,
            }
        )
        trace = list(state.get("trace", [])) + ["human_review"]
        return {
            "final_answer": updated_final,
            "trace": trace,
        }

    def route_after_router(state: AgentState) -> str:
        route = state.get("route")
        if route is None or route.intent in ("clarify", "out_of_scope"):
            return "clarify"
        if route.intent == "general_chat":
            return "general_chat"
        if route.intent == "claim_adjudication":
            return "mcp_tools"
        return "retrieve"

    def route_after_grade(state: AgentState) -> str:
        route = state.get("route")
        is_claim = state.get("payout_breakdown") is not None or (
            route is not None and route.intent == "claim_adjudication"
        )
        if state.get("evidence_relevant"):
            return "exclusion_critic" if is_claim else "synthesize"
        if state.get("rewrite_count", 0) < state.get("max_rewrites", max_rewrites):
            return "rewrite_query"
        if is_claim:
            return "exclusion_critic"
        return "abstain"

    def route_after_synthesize(state: AgentState) -> str:
        final = state.get("final_answer")
        if final is not None and final.requires_human_approval:
            return "human_review"
        return END

    builder = StateGraph(AgentState)
    builder.add_node("router", router_node)
    builder.add_node("clarify", clarify_node)
    builder.add_node("general_chat", general_chat_node)
    builder.add_node("mcp_tools", mcp_tools_node)
    builder.add_node("retrieve", retrieve_node)
    builder.add_node("grade_evidence", grade_evidence_node)
    builder.add_node("rewrite_query", rewrite_query_node)
    builder.add_node("abstain", abstain_node)
    builder.add_node("exclusion_critic", exclusion_critic_node)
    builder.add_node("synthesize", synthesize_node)
    builder.add_node("human_review", human_review_node)

    builder.add_edge(START, "router")
    builder.add_conditional_edges(
        "router",
        route_after_router,
        {
            "clarify": "clarify",
            "general_chat": "general_chat",
            "mcp_tools": "mcp_tools",
            "retrieve": "retrieve",
        },
    )
    builder.add_edge("clarify", END)
    builder.add_edge("general_chat", END)
    builder.add_edge("mcp_tools", "retrieve")
    builder.add_edge("retrieve", "grade_evidence")
    builder.add_conditional_edges(
        "grade_evidence",
        route_after_grade,
        {
            "exclusion_critic": "exclusion_critic",
            "synthesize": "synthesize",
            "rewrite_query": "rewrite_query",
            "abstain": "abstain",
        },
    )
    builder.add_edge("rewrite_query", "retrieve")
    builder.add_edge("exclusion_critic", "synthesize")
    builder.add_conditional_edges(
        "synthesize",
        route_after_synthesize,
        {
            "human_review": "human_review",
            END: END,
        },
    )
    builder.add_edge("human_review", END)
    builder.add_edge("abstain", END)

    return builder.compile(
        checkpointer=checkpointer or MemorySaver(serde=_create_checkpoint_serde())
    )
