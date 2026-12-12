from __future__ import annotations

from datetime import date
from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from veritas.agent.llm import AgentLLM
from veritas.agent.state import AgentState, FinalAnswer
from veritas.retrieval.hybrid import HybridRetriever
from veritas.tools.calculator import calculate_claim_payout
from veritas.tools.db import PolicyDatabase
from veritas.tools.models import PayoutCalculationRequest


def build_policy_agent_graph(
    retriever: HybridRetriever,
    db: PolicyDatabase,
    llm: AgentLLM,
    max_rewrites: int = 2,
    checkpointer: Any | None = None,
) -> Any:
    """Compile the stateful, cyclic LangGraph policy adjudication workflow."""

    def router_node(state: AgentState) -> dict[str, Any]:
        query = state["query"]
        route = llm.route_query(query)
        trace = list(state.get("trace", [])) + ["router"]
        return {
            "active_query": query,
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

    def mcp_tools_node(state: AgentState) -> dict[str, Any]:
        route = state["route"]
        trace = list(state.get("trace", [])) + ["mcp_tools"]
        if route is None or not route.member_id:
            return {"trace": trace}

        member = db.get_member_policy(route.member_id)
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
            payout = calculate_claim_payout(member, req)

        return {
            "route": updated_route,
            "member_policy": member,
            "payout_breakdown": payout,
            "trace": trace,
        }

    def retrieve_node(state: AgentState) -> dict[str, Any]:
        route = state.get("route")
        doc_filter = route.policy_code if route else None
        results = retriever.search(
            query=state["active_query"],
            top_k=4,
            doc_id=doc_filter,
        )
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

    def synthesize_node(state: AgentState) -> dict[str, Any]:
        chunks = state.get("retrieved_chunks", [])
        payout = state.get("payout_breakdown")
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

        verified = draft.model_copy(
            update={
                "citations": verified_citations,
                "requires_human_approval": requires_hitl,
                "escalation_reasons": escalation_reasons,
                "approved_payout_inr": approved_payout,
            }
        )
        trace = list(state.get("trace", [])) + ["synthesize"]
        return {
            "final_answer": verified,
            "trace": trace,
        }

    def route_after_router(state: AgentState) -> str:
        route = state.get("route")
        if route is None or route.intent == "clarify":
            return "clarify"
        if route.intent == "claim_adjudication":
            return "mcp_tools"
        return "retrieve"

    def route_after_grade(state: AgentState) -> str:
        if state.get("evidence_relevant"):
            return "synthesize"
        if state.get("rewrite_count", 0) < state.get("max_rewrites", max_rewrites):
            return "rewrite_query"
        if state.get("payout_breakdown") is not None:
            return "synthesize"
        return "abstain"

    builder = StateGraph(AgentState)
    builder.add_node("router", router_node)
    builder.add_node("clarify", clarify_node)
    builder.add_node("mcp_tools", mcp_tools_node)
    builder.add_node("retrieve", retrieve_node)
    builder.add_node("grade_evidence", grade_evidence_node)
    builder.add_node("rewrite_query", rewrite_query_node)
    builder.add_node("abstain", abstain_node)
    builder.add_node("synthesize", synthesize_node)

    builder.add_edge(START, "router")
    builder.add_conditional_edges(
        "router",
        route_after_router,
        {
            "clarify": "clarify",
            "mcp_tools": "mcp_tools",
            "retrieve": "retrieve",
        },
    )
    builder.add_edge("clarify", END)
    builder.add_edge("mcp_tools", "retrieve")
    builder.add_edge("retrieve", "grade_evidence")
    builder.add_conditional_edges(
        "grade_evidence",
        route_after_grade,
        {
            "synthesize": "synthesize",
            "rewrite_query": "rewrite_query",
            "abstain": "abstain",
        },
    )
    builder.add_edge("rewrite_query", "retrieve")
    builder.add_edge("synthesize", END)
    builder.add_edge("abstain", END)

    return builder.compile(checkpointer=checkpointer or MemorySaver())
