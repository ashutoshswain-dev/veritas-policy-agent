from __future__ import annotations

import json
import os
import time
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from langgraph.types import Command

from veritas.agent.graph import build_policy_agent_graph, create_sqlite_checkpointer
from veritas.agent.llm import AgentLLM, DeterministicRuleLLM, GeminiAgentLLM
from veritas.api.schemas import (
    ApprovalRequest,
    HealthResponse,
    QueryRequest,
    QueryResponse,
    ThreadStateResponse,
)
from veritas.ingestion.chunker import load_policy_corpus
from veritas.observability.logging import get_logger, log_event
from veritas.retrieval.embedder import (
    DeterministicHashEmbedder,
    Embedder,
    LocalSentenceEmbedder,
)
from veritas.retrieval.hybrid import HybridRetriever
from veritas.tools.db import DEFAULT_DB_PATH, PolicyDatabase

logger = get_logger("veritas.api")


def _extract_interrupt_payload(raw_interrupts: Any) -> dict[str, Any] | None:
    if not raw_interrupts:
        return None
    first = raw_interrupts[0] if isinstance(raw_interrupts, (list, tuple)) else raw_interrupts
    value = getattr(first, "value", first)
    return value if isinstance(value, dict) else {"detail": str(value)}


def _format_sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


def _build_default_embedder() -> tuple[Embedder, str]:
    mode = os.environ.get("VERITAS_EMBEDDER", "hash").strip().lower()
    if mode == "local":
        return LocalSentenceEmbedder(), "LocalSentenceEmbedder"
    return DeterministicHashEmbedder(), "DeterministicHashEmbedder"


def _build_default_llm() -> tuple[AgentLLM, str]:
    if os.environ.get("GEMINI_API_KEY") and os.environ.get("VERITAS_LLM", "auto") != "rule":
        return GeminiAgentLLM(), "GeminiAgentLLM"
    return DeterministicRuleLLM(), "DeterministicRuleLLM"


def create_app(
    policies_dir: Path | str = Path("data/policies"),
    db_path: Path | str = DEFAULT_DB_PATH,
    checkpoint_db_path: Path | str = Path("data/checkpoints.db"),
    embedder: Embedder | None = None,
    llm: AgentLLM | None = None,
) -> FastAPI:
    chunks = load_policy_corpus(Path(policies_dir))
    if embedder is None:
        resolved_embedder, embedder_mode = _build_default_embedder()
    else:
        resolved_embedder = embedder
        embedder_mode = type(embedder).__name__

    if llm is None:
        resolved_llm, llm_mode = _build_default_llm()
    else:
        resolved_llm = llm
        llm_mode = type(llm).__name__

    retriever = HybridRetriever(chunks=chunks, embedder=resolved_embedder)
    db = PolicyDatabase(db_path)
    db.seed_sample_data()
    checkpointer, checkpoint_conn = create_sqlite_checkpointer(checkpoint_db_path)
    graph = build_policy_agent_graph(
        retriever=retriever,
        db=db,
        llm=resolved_llm,
        checkpointer=checkpointer,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        log_event(
            logger,
            "veritas_api_started",
            chunks_indexed=len(chunks),
            llm_mode=llm_mode,
            embedder_mode=embedder_mode,
        )
        try:
            yield
        finally:
            checkpoint_conn.close()

    api = FastAPI(
        title="Veritas Policy & Compliance Agent API",
        version="0.1.0",
        lifespan=lifespan,
    )

    @api.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            chunks_indexed=len(chunks),
            llm_mode=llm_mode,
            embedder_mode=embedder_mode,
        )

    @api.post("/v1/query", response_model=QueryResponse)
    def run_query(req: QueryRequest) -> QueryResponse:
        t0 = time.perf_counter()
        thread_id = req.thread_id or f"thr-{uuid.uuid4().hex[:12]}"
        config = {"configurable": {"thread_id": thread_id}}

        result = graph.invoke({"query": req.query}, config=config)
        interrupt_payload = _extract_interrupt_payload(result.get("__interrupt__"))
        status = "PENDING_APPROVAL" if interrupt_payload is not None else "COMPLETED"
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        log_event(
            logger,
            "query_completed",
            thread_id=thread_id,
            status=status,
            trace=result.get("trace", []),
            latency_ms=latency_ms,
        )
        return QueryResponse(
            thread_id=thread_id,
            status=status,
            trace=result.get("trace", []),
            final_answer=result.get("final_answer"),
            interrupt_payload=interrupt_payload,
            latency_ms=latency_ms,
        )

    @api.post("/v1/query/stream")
    def stream_query(req: QueryRequest) -> StreamingResponse:
        thread_id = req.thread_id or f"thr-{uuid.uuid4().hex[:12]}"
        config = {"configurable": {"thread_id": thread_id}}

        def event_generator() -> Iterator[str]:
            t0 = time.perf_counter()
            yield _format_sse("start", {"thread_id": thread_id})
            interrupt_payload: dict[str, Any] | None = None

            for update in graph.stream(
                {"query": req.query},
                config=config,
                stream_mode="updates",
            ):
                for node_name, node_output in update.items():
                    if node_name == "__interrupt__":
                        interrupt_payload = _extract_interrupt_payload(node_output)
                        yield _format_sse(
                            "interrupt",
                            {"thread_id": thread_id, "payload": interrupt_payload},
                        )
                    else:
                        yield _format_sse(
                            "node",
                            {
                                "thread_id": thread_id,
                                "node": node_name,
                                "keys": sorted(node_output.keys())
                                if isinstance(node_output, dict)
                                else [],
                            },
                        )

            snapshot = graph.get_state(config)
            values = snapshot.values or {}
            final_answer = values.get("final_answer")
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            yield _format_sse(
                "final",
                {
                    "thread_id": thread_id,
                    "status": "PENDING_APPROVAL" if interrupt_payload else "COMPLETED",
                    "trace": values.get("trace", []),
                    "final_answer": final_answer.model_dump(mode="json")
                    if final_answer
                    else None,
                    "interrupt_payload": interrupt_payload,
                    "latency_ms": latency_ms,
                },
            )

        return StreamingResponse(event_generator(), media_type="text/event-stream")

    @api.get("/v1/threads/{thread_id}", response_model=ThreadStateResponse)
    def get_thread_state(thread_id: str) -> ThreadStateResponse:
        config = {"configurable": {"thread_id": thread_id}}
        snapshot = graph.get_state(config)
        if not snapshot.values:
            raise HTTPException(status_code=404, detail=f"Thread '{thread_id}' not found.")

        pending_interrupts = [
            intr for task in snapshot.tasks for intr in getattr(task, "interrupts", ())
        ]
        interrupt_payload = _extract_interrupt_payload(pending_interrupts)
        status = "PENDING_APPROVAL" if snapshot.next else "COMPLETED"
        return ThreadStateResponse(
            thread_id=thread_id,
            status=status,
            next_nodes=list(snapshot.next),
            trace=snapshot.values.get("trace", []),
            final_answer=snapshot.values.get("final_answer"),
            interrupt_payload=interrupt_payload,
        )

    @api.post("/v1/threads/{thread_id}/approve", response_model=QueryResponse)
    def approve_thread(thread_id: str, req: ApprovalRequest) -> QueryResponse:
        t0 = time.perf_counter()
        config = {"configurable": {"thread_id": thread_id}}
        snapshot = graph.get_state(config)
        if not snapshot.values:
            raise HTTPException(status_code=404, detail=f"Thread '{thread_id}' not found.")
        if "human_review" not in snapshot.next:
            raise HTTPException(
                status_code=409,
                detail=f"Thread '{thread_id}' is not awaiting human approval.",
            )

        result = graph.invoke(
            Command(
                resume={
                    "approved": req.approved,
                    "reviewer": req.reviewer,
                    "notes": req.notes,
                }
            ),
            config=config,
        )
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        log_event(
            logger,
            "human_review_resumed",
            thread_id=thread_id,
            approved=req.approved,
            reviewer=req.reviewer,
            latency_ms=latency_ms,
        )
        return QueryResponse(
            thread_id=thread_id,
            status="COMPLETED",
            trace=result.get("trace", []),
            final_answer=result.get("final_answer"),
            interrupt_payload=None,
            latency_ms=latency_ms,
        )

    return api


app = create_app()
