from __future__ import annotations

import json
import os
import threading
import time
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    Header,
    HTTPException,
    Request,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import HTMLResponse, PlainTextResponse, StreamingResponse
from langgraph.types import Command

from veritas.agent.critic import run_exclusion_critic
from veritas.agent.graph import build_policy_agent_graph, create_sqlite_checkpointer
from veritas.agent.llm import AgentLLM, DeterministicRuleLLM, GeminiAgentLLM
from veritas.agent.resilience import ResilientAgentLLM
from veritas.agent.state import Citation, CriticFinding, RouteDecision
from veritas.api.schemas import (
    ApprovalRequest,
    AuditTrailResponse,
    ClaimPdfAdjudicationResponse,
    HealthResponse,
    IngestResult,
    PolicyIngestRequest,
    QueryRequest,
    QueryResponse,
    ThreadStateResponse,
)
from veritas.api.ui import UNDERWRITER_WORKBENCH_HTML
from veritas.ingestion.claim_parser import (
    format_deduction_ledger_markdown,
    parse_claim_bill_pdf_bytes,
)
from veritas.ingestion.registry import PolicyCorpusManager
from veritas.observability.audit import AuditEvent, AuditLedger
from veritas.observability.logging import get_logger, log_event
from veritas.observability.metrics import MetricsRegistry
from veritas.retrieval.embedder import (
    DeterministicHashEmbedder,
    Embedder,
    LocalSentenceEmbedder,
)
from veritas.retrieval.hybrid import HybridRetriever
from veritas.retrieval.reranker import (
    CrossEncoderReranker,
    LexicalOverlapReranker,
    Reranker,
)
from veritas.retrieval.vector_store import SqliteVectorStore
from veritas.security.auth import Principal, authenticate_api_key, require_role
from veritas.security.guardrails import (
    PromptInjectionError,
    check_prompt_injection,
    redact_pii,
)
from veritas.tools.calculator import calculate_claim_payout
from veritas.tools.db import DEFAULT_DB_PATH, PolicyDatabase
from veritas.tools.models import PayoutBreakdown, PayoutCalculationRequest

logger = get_logger("veritas.api")

AuthPrincipal = Annotated[Principal, Depends(authenticate_api_key)]
UnderwriterPrincipal = Annotated[Principal, Depends(require_role("underwriter"))]
AdminPrincipal = Annotated[Principal, Depends(require_role("admin"))]


def _extract_interrupt_payload(raw_interrupts: Any) -> dict[str, Any] | None:
    if not raw_interrupts:
        return None
    first = raw_interrupts[0] if isinstance(raw_interrupts, (list, tuple)) else raw_interrupts
    value = getattr(first, "value", first)
    return value if isinstance(value, dict) else {"detail": str(value)}


def _format_sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


def _build_decision_memo_markdown(
    *,
    thread_id: str,
    thread_status: str,
    decision_summary: str,
    payout: PayoutBreakdown | None,
    citations: list[Citation],
    critic_findings: list[CriticFinding],
    review_status: str,
    reviewer: str | None,
    reviewer_notes: str | None,
    escalation_reasons: list[str],
    member_id: str | None,
    events: list[AuditEvent],
    audit_chain_valid: bool,
) -> str:
    generated_at = datetime.now(UTC).isoformat()
    latest_event = events[-1] if events else None
    latest_hash = latest_event.event_hash if latest_event else "NONE_RECORDED"
    lines: list[str] = [
        f"# Veritas Underwriter Decision Memo — `{thread_id}`",
        "",
        f"- **Generated At (UTC):** `{generated_at}`",
        f"- **Thread Status:** `{thread_status}`",
        f"- **Member ID:** `{member_id or 'N/A'}`",
        f"- **Policy Code:** `{payout.policy_code if payout else 'N/A'}`",
        "",
        "## 1. Claim Decision & Summary",
        "",
        decision_summary or "_No decision summary recorded._",
        "",
        "## 2. Itemized Payout Math",
        "",
    ]
    if payout is not None:
        lines.extend(
            [
                "| Component | Amount (INR) |",
                "| --- | --- |",
                f"| Claimed / Billed Amount | INR {payout.claimed_amount_inr:,.2f} |",
                f"| Room Rent Disallowance | - INR {payout.room_rent_disallowed_inr:,.2f} |",
                f"| Deductible Applied | - INR {payout.deductible_applied_inr:,.2f} |",
                f"| Co-Pay Applied | - INR {payout.copay_applied_inr:,.2f} |",
                f"| Sum Insured Cap Applied | - INR {payout.sum_insured_cap_applied_inr:,.2f} |",
                f"| **Net Approved Payout** | **INR {payout.approved_payout_inr:,.2f}** |",
                "",
                f"- **Eligible:** `{payout.eligible}`",
            ]
        )
        if payout.denial_reason:
            lines.append(f"- **Denial Reason:** {payout.denial_reason}")
        if payout.applied_rules:
            lines.append(f"- **Applied Rules:** {'; '.join(payout.applied_rules)}")
    else:
        lines.append("_No deterministic payout calculation recorded for this thread._")

    lines.extend(["", "## 3. Cited Policy Clauses", ""])
    if citations:
        for c in citations:
            lines.append(f"- `{c.chunk_id}` ({c.doc_id} — {c.section_path})")
    else:
        lines.append("_No policy citations recorded._")

    lines.extend(["", "## 4. Critic Findings (Coverage vs. Exclusion & Anomaly Check)", ""])
    if critic_findings:
        for f in critic_findings:
            cite = f" (`{f.chunk_id}`)" if f.chunk_id else ""
            lines.append(f"- **[{f.severity}] `{f.rule_code}`:** {f.explanation}{cite}")
    else:
        lines.append("_No exclusion or anomaly findings flagged._")

    esc_text = ", ".join(escalation_reasons) if escalation_reasons else "None"
    latest_type = latest_event.event_type if latest_event else "N/A"
    latest_ts = latest_event.recorded_at if latest_event else "N/A"
    lines.extend(
        [
            "",
            "## 5. HITL Reviewer Approval Metadata",
            "",
            f"- **Human Review Status:** `{review_status}`",
            f"- **Reviewer:** `{reviewer or 'N/A'}`",
            f"- **Reviewer Notes:** {reviewer_notes or 'N/A'}",
            f"- **Escalation Reasons:** {esc_text}",
            "",
            "## 6. Cryptographic Audit Stamp (HMAC-SHA256)",
            "",
            f"- **Audit Chain Integrity:** `{'VALID' if audit_chain_valid else 'INVALID'}`",
            f"- **Total Thread Events:** `{len(events)}`",
            f"- **Latest Event Type:** `{latest_type}`",
            f"- **Latest Event Timestamp:** `{latest_ts}`",
            f"- **Latest `event_hash`:** `{latest_hash}`",
        ]
    )
    return "\n".join(lines) + "\n"


def _render_decision_memo_html(markdown_body: str, thread_id: str) -> str:
    import html

    escaped = html.escape(markdown_body)
    return (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'/>"
        f"<title>Veritas Decision Memo - {html.escape(thread_id)}</title>"
        "<style>body{font-family:system-ui,-apple-system,sans-serif;max-width:860px;"
        "margin:40px auto;padding:0 20px;color:#0f172a;background:#f8fafc;}"
        "pre{white-space:pre-wrap;background:#fff;border:1px solid #cbd5e1;"
        "border-radius:10px;padding:24px;line-height:1.6;font-size:14px;}</style>"
        f"</head><body><pre>{escaped}</pre></body></html>"
    )


def _resolve_request_id(request: Request) -> str:
    header_id = request.headers.get("X-Request-ID", "").strip()
    return header_id or f"req-{uuid.uuid4().hex[:12]}"


def _build_default_embedder() -> tuple[Embedder, str]:
    mode = os.environ.get("VERITAS_EMBEDDER", "hash").strip().lower()
    if mode == "local":
        return LocalSentenceEmbedder(), "LocalSentenceEmbedder"
    return DeterministicHashEmbedder(), "DeterministicHashEmbedder"


def _build_default_reranker() -> Reranker:
    mode = os.environ.get("VERITAS_RERANKER", "lexical").strip().lower()
    if mode == "cross_encoder":
        return CrossEncoderReranker()
    return LexicalOverlapReranker()


def _load_dotenv_if_present(env_path: Path = Path(".env")) -> None:
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip().strip("'").strip('"')
        if key and key not in os.environ:
            os.environ[key] = val


def _build_default_llm(on_failover: Any = None) -> tuple[AgentLLM, str]:
    _load_dotenv_if_present()
    if os.environ.get("GEMINI_API_KEY") and os.environ.get("VERITAS_LLM", "auto") != "rule":
        resilient = ResilientAgentLLM(
            primary=GeminiAgentLLM(),
            fallback=DeterministicRuleLLM(),
            on_failover=on_failover,
        )
        return resilient, "Resilient(GeminiAgentLLM)"
    return DeterministicRuleLLM(), "DeterministicRuleLLM"


def create_app(
    policies_dir: Path | str = Path("data/policies"),
    db_path: Path | str = DEFAULT_DB_PATH,
    checkpoint_db_path: Path | str = Path("data/checkpoints.db"),
    audit_db_path: Path | str | None = None,
    vector_db_path: Path | str | None = None,
    embedder: Embedder | None = None,
    llm: AgentLLM | None = None,
) -> FastAPI:
    metrics = MetricsRegistry()

    def _record_failover() -> None:
        metrics.inc("veritas_llm_failovers_total")

    if embedder is None:
        resolved_embedder, embedder_mode = _build_default_embedder()
    else:
        resolved_embedder = embedder
        embedder_mode = type(embedder).__name__

    if llm is None:
        resolved_llm, llm_mode = _build_default_llm(on_failover=_record_failover)
    else:
        resolved_llm = llm
        llm_mode = type(llm).__name__

    base_dir = Path(db_path).parent
    corpus_manager = PolicyCorpusManager(
        policies_dir=policies_dir,
        state_db_path=base_dir / "ingestion.db",
    )
    resolved_vector_path = (
        Path(vector_db_path) if vector_db_path is not None else base_dir / "vectors.db"
    )
    vector_store = SqliteVectorStore(resolved_vector_path)
    reranker = _build_default_reranker()

    def _make_retriever() -> HybridRetriever:
        return HybridRetriever(
            chunks=corpus_manager.chunks,
            embedder=resolved_embedder,
            vector_store=vector_store,
            reranker=reranker,
        )

    retriever = _make_retriever()
    db = PolicyDatabase(db_path)
    db.seed_sample_data()
    checkpointer, checkpoint_conn = create_sqlite_checkpointer(checkpoint_db_path)
    resolved_audit_path = (
        Path(audit_db_path) if audit_db_path is not None else base_dir / "audit.db"
    )
    audit = AuditLedger(resolved_audit_path)
    _locks_guard = threading.Lock()
    _thread_locks: dict[str, threading.Lock] = {}

    def _get_thread_lock(tid: str) -> threading.Lock:
        with _locks_guard:
            lock = _thread_locks.get(tid)
            if lock is None:
                lock = threading.Lock()
                _thread_locks[tid] = lock
            return lock

    graph = build_policy_agent_graph(
        retriever=retriever,
        db=db,
        llm=resolved_llm,
        checkpointer=checkpointer,
    )

    def _get_prior_conversations_context(
        current_thread_id: str, max_threads: int = 5
    ) -> list[dict[str, str]]:
        """Collect compact summaries of recent prior threads for cross-thread recall."""
        try:
            rows = checkpoint_conn.execute(
                "SELECT thread_id FROM checkpoints WHERE thread_id != ? "
                "GROUP BY thread_id ORDER BY MAX(rowid) DESC LIMIT ?",
                (current_thread_id, max_threads),
            ).fetchall()
        except Exception:
            return []

        summaries: list[dict[str, str]] = []
        for (tid,) in rows:
            try:
                snap = graph.get_state({"configurable": {"thread_id": tid}})
                msgs = (snap.values or {}).get("messages", [])
                if not msgs:
                    continue
                snippets = [
                    f"{m.get('role', 'user')}: {' '.join(m.get('content', '').split())[:150]}"
                    for m in msgs[-4:]
                    if m.get("content")
                ]
                if snippets:
                    summaries.append({"thread_id": str(tid), "summary": " | ".join(snippets)})
            except Exception:
                continue
        return summaries

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        log_event(
            logger,
            "veritas_api_started",
            chunks_indexed=len(corpus_manager.chunks),
            llm_mode=llm_mode,
            embedder_mode=embedder_mode,
        )
        try:
            yield
        finally:
            checkpoint_conn.close()
            vector_store.close()

    api = FastAPI(
        title="Veritas Policy & Compliance Agent API",
        version="0.5.0",
        lifespan=lifespan,
    )

    @api.middleware("http")
    async def attach_request_id(request: Request, call_next: Any) -> Response:
        req_id = _resolve_request_id(request)
        request.state.request_id = req_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        return response

    @api.post("/v1/system/llm-key")
    def set_llm_key(payload: dict[str, Any]) -> dict[str, Any]:
        nonlocal resolved_llm, llm_mode
        api_key = str(payload.get("api_key", "")).strip()
        if not api_key:
            os.environ.pop("GEMINI_API_KEY", None)
            resolved_llm = DeterministicRuleLLM()
            llm_mode = "DeterministicRuleLLM"
        else:
            os.environ["GEMINI_API_KEY"] = api_key
            Path(".env").write_text(f'GEMINI_API_KEY="{api_key}"\n', encoding="utf-8")
            resolved_llm = ResilientAgentLLM(
                primary=GeminiAgentLLM(api_key=api_key),
                fallback=DeterministicRuleLLM(),
                on_failover=_record_failover,
            )
            llm_mode = "Resilient(GeminiAgentLLM)"
        nonlocal graph
        graph = build_policy_agent_graph(
                retriever=retriever,
                db=db,
                llm=resolved_llm,
                checkpointer=checkpointer,
            )
        return {"status": "ok", "llm_mode": llm_mode}

    @api.get("/v1/policies")
    def list_policies() -> dict[str, Any]:
        grouped: dict[str, dict[str, Any]] = {}
        for ch in corpus_manager._chunks:
            entry = grouped.setdefault(
                ch.doc_id,
                {"doc_id": ch.doc_id, "title": ch.title, "chunk_count": 0},
            )
            entry["chunk_count"] += 1
        return {"policies": sorted(grouped.values(), key=lambda x: x["doc_id"])}

    @api.get("/v1/system/status")
    def system_status() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": "0.5.0",
            "llm_mode": llm_mode,
            "gemini_model": getattr(getattr(resolved_llm, "primary", resolved_llm), "model", None),
            "embedder_mode": embedder_mode,
            "chunks_indexed": len(corpus_manager._chunks),
            "audit_chain_valid": audit.verify_integrity(),
        }

    @api.get("/health", response_model=HealthResponse)
    @api.get("/healthz", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            chunks_indexed=len(corpus_manager.chunks),
            llm_mode=llm_mode,
            embedder_mode=embedder_mode,
        )

    @api.get("/metrics", response_class=PlainTextResponse)
    def prometheus_metrics() -> PlainTextResponse:
        return PlainTextResponse(
            metrics.render_prometheus(),
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )

    @api.get("/ui", response_class=HTMLResponse)
    def underwriter_workbench() -> HTMLResponse:
        return HTMLResponse(UNDERWRITER_WORKBENCH_HTML)

    @api.post("/v1/policies/ingest", response_model=IngestResult)
    def ingest_policy(
        req: PolicyIngestRequest,
        request: Request,
        principal: AdminPrincipal,
    ) -> IngestResult:
        nonlocal retriever, graph
        t0 = time.perf_counter()
        req_id = getattr(request.state, "request_id", _resolve_request_id(request))
        ingested = corpus_manager.ingest_markdown_document(
            doc_id=req.doc_id,
            title=req.title,
            category=req.category,
            effective_date=req.effective_date,
            body_markdown=req.body_markdown,
        )
        if not ingested.deduplicated:
            retriever = _make_retriever()
            graph = build_policy_agent_graph(
                retriever=retriever,
                db=db,
                llm=resolved_llm,
                checkpointer=checkpointer,
            )

        audit.append_event(
            thread_id=f"policy-{ingested.doc_id}",
            request_id=req_id,
            actor_key_id=principal.key_id,
            actor_role=principal.role,
            event_type="POLICY_INGESTED",
            payload=ingested.model_dump(mode="json"),
        )
        metrics.observe_duration(time.perf_counter() - t0)
        metrics.inc("veritas_requests_total", endpoint="/v1/policies/ingest", status="200")
        return ingested


    @api.post("/v1/policies/ingest/pdf", response_model=IngestResult)
    async def ingest_policy_pdf(
        request: Request,
        principal: AdminPrincipal,
        file: Annotated[UploadFile, File(...)],
        doc_id: Annotated[str, Form(min_length=2, max_length=32)],
        title: Annotated[str, Form(min_length=2, max_length=200)],
        category: Annotated[str, Form(min_length=2, max_length=80)] = "compliance_policy",
        effective_date: Annotated[str, Form(min_length=8, max_length=32)] = "2026-01-01",
    ) -> IngestResult:
        nonlocal retriever, graph
        t0 = time.perf_counter()
        req_id = getattr(request.state, "request_id", _resolve_request_id(request))

        filename = (file.filename or "").lower()
        content_type = (file.content_type or "").lower()
        if not filename.endswith(".pdf") and content_type not in {
            "application/pdf",
            "application/x-pdf",
        }:
            metrics.inc("veritas_requests_total", endpoint="/v1/policies/ingest/pdf", status="400")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uploaded file must be a PDF (.pdf).",
            )

        pdf_bytes = await file.read()
        try:
            ingested = corpus_manager.ingest_pdf_bytes(
                doc_id=doc_id,
                title=title,
                category=category,
                effective_date=effective_date,
                pdf_bytes=pdf_bytes,
            )
        except ValueError as exc:
            metrics.inc("veritas_requests_total", endpoint="/v1/policies/ingest/pdf", status="400")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc

        if not ingested.deduplicated:
            retriever = _make_retriever()
            graph = build_policy_agent_graph(
                retriever=retriever,
                db=db,
                llm=resolved_llm,
                checkpointer=checkpointer,
            )

        audit.append_event(
            thread_id=f"policy-{ingested.doc_id}",
            request_id=req_id,
            actor_key_id=principal.key_id,
            actor_role=principal.role,
            event_type="POLICY_PDF_INGESTED",
            payload={
                **ingested.model_dump(mode="json"),
                "source_filename": file.filename or "upload.pdf",
            },
        )
        metrics.observe_duration(time.perf_counter() - t0)
        metrics.inc("veritas_requests_total", endpoint="/v1/policies/ingest/pdf", status="200")
        return ingested

    @api.post("/v1/query", response_model=QueryResponse)
    def run_query(
        req: QueryRequest,
        request: Request,
        principal: AuthPrincipal,
    ) -> QueryResponse:
        req_id = getattr(request.state, "request_id", _resolve_request_id(request))
        try:
            check_prompt_injection(req.query)
        except PromptInjectionError as exc:
            metrics.inc("veritas_requests_total", endpoint="/v1/query", status="400")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc

        sanitized_query = redact_pii(req.query)
        t0 = time.perf_counter()
        thread_id = req.thread_id or f"thr-{uuid.uuid4().hex[:12]}"
        config = {"configurable": {"thread_id": thread_id}}
        prior_conversations = _get_prior_conversations_context(thread_id)

        result = graph.invoke(
            {
                "query": sanitized_query,
                "prior_conversations": prior_conversations,
                "quoted_turn": req.quoted_turn,
            },
            config=config,
        )
        interrupt_payload = _extract_interrupt_payload(result.get("__interrupt__"))
        graph_status = "PENDING_APPROVAL" if interrupt_payload is not None else "COMPLETED"
        elapsed = time.perf_counter() - t0
        latency_ms = round(elapsed * 1000.0, 2)
        final_answer = result.get("final_answer")

        metrics.observe_duration(elapsed)
        metrics.inc("veritas_requests_total", endpoint="/v1/query", status=graph_status)
        if graph_status == "PENDING_APPROVAL":
            metrics.inc("veritas_hitl_escalations_total")
        if final_answer and final_answer.abstained:
            metrics.inc("veritas_abstentions_total")

        audit.append_event(
            thread_id=thread_id,
            request_id=req_id,
            actor_key_id=principal.key_id,
            actor_role=principal.role,
            event_type="QUERY_ADJUDICATED",
            payload={
                "status": graph_status,
                "trace": result.get("trace", []),
                "approved_payout_inr": (
                    final_answer.approved_payout_inr if final_answer else None
                ),
                "requires_human_approval": (
                    final_answer.requires_human_approval if final_answer else False
                ),
                "citations": (
                    [c.model_dump(mode="json") for c in final_answer.citations]
                    if final_answer
                    else []
                ),
            },
        )

        log_event(
            logger,
            "query_completed",
            request_id=req_id,
            thread_id=thread_id,
            actor_role=principal.role,
            status=graph_status,
            trace=result.get("trace", []),
            latency_ms=latency_ms,
        )
        return QueryResponse(
            thread_id=thread_id,
            request_id=req_id,
            status=graph_status,
            trace=result.get("trace", []),
            final_answer=final_answer,
            interrupt_payload=interrupt_payload,
            latency_ms=latency_ms,
        )

    @api.post("/v1/query/stream")
    def stream_query(
        req: QueryRequest,
        request: Request,
        principal: AuthPrincipal,
    ) -> StreamingResponse:
        req_id = getattr(request.state, "request_id", _resolve_request_id(request))
        try:
            check_prompt_injection(req.query)
        except PromptInjectionError as exc:
            metrics.inc("veritas_requests_total", endpoint="/v1/query/stream", status="400")
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc

        sanitized_query = redact_pii(req.query)
        thread_id = req.thread_id or f"thr-{uuid.uuid4().hex[:12]}"
        config = {"configurable": {"thread_id": thread_id}}
        prior_conversations = _get_prior_conversations_context(thread_id)

        def event_generator() -> Iterator[str]:
            t0 = time.perf_counter()
            yield _format_sse("start", {"thread_id": thread_id, "request_id": req_id})
            interrupt_payload: dict[str, Any] | None = None

            for update in graph.stream(
                {
                    "query": sanitized_query,
                    "prior_conversations": prior_conversations,
                    "quoted_turn": req.quoted_turn,
                },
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
            elapsed = time.perf_counter() - t0
            latency_ms = round(elapsed * 1000.0, 2)
            stream_status = "PENDING_APPROVAL" if interrupt_payload else "COMPLETED"

            metrics.observe_duration(elapsed)
            metrics.inc("veritas_requests_total", endpoint="/v1/query/stream", status=stream_status)
            if stream_status == "PENDING_APPROVAL":
                metrics.inc("veritas_hitl_escalations_total")
            if final_answer and final_answer.abstained:
                metrics.inc("veritas_abstentions_total")

            audit.append_event(
                thread_id=thread_id,
                request_id=req_id,
                actor_key_id=principal.key_id,
                actor_role=principal.role,
                event_type="QUERY_STREAM_COMPLETED",
                payload={
                    "status": stream_status,
                    "trace": values.get("trace", []),
                },
            )

            yield _format_sse(
                "final",
                {
                    "thread_id": thread_id,
                    "request_id": req_id,
                    "status": stream_status,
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
    def get_thread_state(
        thread_id: str,
        _principal: UnderwriterPrincipal,
    ) -> ThreadStateResponse:
        config = {"configurable": {"thread_id": thread_id}}
        snapshot = graph.get_state(config)
        if not snapshot.values:
            raise HTTPException(status_code=404, detail=f"Thread '{thread_id}' not found.")

        pending_interrupts = [
            intr for task in snapshot.tasks for intr in getattr(task, "interrupts", ())
        ]
        interrupt_payload = _extract_interrupt_payload(pending_interrupts)
        thread_status = "PENDING_APPROVAL" if snapshot.next else "COMPLETED"
        return ThreadStateResponse(
            thread_id=thread_id,
            status=thread_status,
            next_nodes=list(snapshot.next),
            trace=snapshot.values.get("trace", []),
            final_answer=snapshot.values.get("final_answer"),
            interrupt_payload=interrupt_payload,
        )

    @api.post("/v1/threads/{thread_id}/approve", response_model=QueryResponse)
    def approve_thread(
        thread_id: str,
        req: ApprovalRequest,
        request: Request,
        principal: UnderwriterPrincipal,
        idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    ) -> QueryResponse:
        req_id = getattr(request.state, "request_id", _resolve_request_id(request))
        cache_key = f"{thread_id}:{idempotency_key}" if idempotency_key else None

        with _get_thread_lock(thread_id):
            if cache_key:
                cached_json = audit.get_idempotent_response(cache_key)
                if cached_json is not None:
                    return QueryResponse.model_validate_json(cached_json)

            config = {"configurable": {"thread_id": thread_id}}
            snapshot = graph.get_state(config)
            if not snapshot.values:
                raise HTTPException(status_code=404, detail=f"Thread '{thread_id}' not found.")
            if "human_review" not in snapshot.next:
                raise HTTPException(
                    status_code=409,
                    detail=f"Thread '{thread_id}' is not awaiting human approval.",
                )

            t0 = time.perf_counter()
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
            elapsed = time.perf_counter() - t0
            latency_ms = round(elapsed * 1000.0, 2)
            final_answer = result.get("final_answer")

            metrics.observe_duration(elapsed)
            metrics.inc("veritas_requests_total", endpoint="/v1/threads/approve", status="200")

            audit.append_event(
                thread_id=thread_id,
                request_id=req_id,
                actor_key_id=principal.key_id,
                actor_role=principal.role,
                event_type="HUMAN_REVIEW_DECIDED",
                payload={
                    "approved": req.approved,
                    "reviewer": req.reviewer,
                    "notes": redact_pii(req.notes),
                    "approved_payout_inr": (
                        final_answer.approved_payout_inr if final_answer else None
                    ),
                    "human_review_status": (
                        final_answer.human_review_status if final_answer else None
                    ),
                },
            )

            log_event(
                logger,
                "human_review_resumed",
                request_id=req_id,
                thread_id=thread_id,
                actor_role=principal.role,
                approved=req.approved,
                reviewer=req.reviewer,
                latency_ms=latency_ms,
            )
            response = QueryResponse(
                thread_id=thread_id,
                request_id=req_id,
                status="COMPLETED",
                trace=result.get("trace", []),
                final_answer=final_answer,
                interrupt_payload=None,
                latency_ms=latency_ms,
            )
            if cache_key:
                audit.save_idempotent_response(cache_key, response.model_dump_json())
            return response

    @api.post("/v1/claims/adjudicate/pdf", response_model=ClaimPdfAdjudicationResponse)
    async def adjudicate_claim_pdf(
        request: Request,
        principal: AuthPrincipal,
        file: Annotated[UploadFile, File(...)],
        member_id: Annotated[str | None, Form()] = None,
        thread_id: Annotated[str | None, Form()] = None,
    ) -> ClaimPdfAdjudicationResponse:
        t0 = time.perf_counter()
        req_id = getattr(request.state, "request_id", _resolve_request_id(request))
        resolved_thread_id = (thread_id or "").strip() or f"thr-{uuid.uuid4().hex[:12]}"

        filename = (file.filename or "").lower()
        content_type = (file.content_type or "").lower()
        if not filename.endswith(".pdf") and content_type not in {
            "application/pdf",
            "application/x-pdf",
        }:
            metrics.inc(
                "veritas_requests_total", endpoint="/v1/claims/adjudicate/pdf", status="400"
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uploaded file must be a PDF (.pdf).",
            )

        pdf_bytes = await file.read()
        try:
            parsed = parse_claim_bill_pdf_bytes(pdf_bytes)
        except ValueError as exc:
            metrics.inc(
                "veritas_requests_total", endpoint="/v1/claims/adjudicate/pdf", status="400"
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc

        try:
            check_prompt_injection(parsed.raw_text)
        except PromptInjectionError as exc:
            metrics.inc(
                "veritas_requests_total", endpoint="/v1/claims/adjudicate/pdf", status="400"
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc

        effective_member_id = (member_id or parsed.member_id or "").strip().upper()
        if not effective_member_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Member ID not found in claim PDF and not provided.",
            )

        member = db.get_member_policy(effective_member_id)
        if member is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Member '{effective_member_id}' not found.",
            )

        parsed_with_member = parsed.model_copy(
            update={"member_id": member.member_id, "policy_code": member.policy_code}
        )
        calc_req = PayoutCalculationRequest(
            member_id=member.member_id,
            claim_date=parsed.claim_date,
            claim_type=parsed.claim_type,
            claimed_amount_inr=parsed.total_billed_inr,
            room_days=parsed.room_days,
            daily_room_rate_inr=parsed.daily_room_rate_inr,
            is_icu=parsed.is_icu,
            is_emergency_accident=parsed.is_emergency_accident,
            is_pre_existing_related=parsed.is_pre_existing_related,
            is_disputed_ped=parsed.is_disputed_ped,
            is_named_procedure=parsed.is_named_procedure,
            is_excluded_procedure=parsed.is_excluded_procedure,
            delay_hours=parsed.delay_hours,
        )
        payout = calculate_claim_payout(member, calc_req)

        clause_results = retriever.search(
            query=f"{member.policy_code} room rent deductible copay waiting period exclusion",
            top_k=5,
            doc_id=member.policy_code,
        )
        retrieved_chunks = [r.chunk for r in clause_results]
        cited_sections = [
            Citation(
                chunk_id=r.chunk.chunk_id,
                doc_id=r.chunk.doc_id,
                section_path=r.chunk.section_path,
            )
            for r in clause_results[:3]
        ]
        synthetic_route = RouteDecision(
            intent="claim_adjudication",
            policy_code=member.policy_code,
            member_id=member.member_id,
            claim_date=parsed.claim_date.isoformat(),
            claim_type=parsed.claim_type,
            claimed_amount_inr=parsed.total_billed_inr,
            room_days=parsed.room_days,
            daily_room_rate_inr=parsed.daily_room_rate_inr,
            is_icu=parsed.is_icu,
            is_emergency_accident=parsed.is_emergency_accident,
            is_pre_existing_related=parsed.is_pre_existing_related,
            is_disputed_ped=parsed.is_disputed_ped,
            is_named_procedure=parsed.is_named_procedure,
            is_excluded_procedure=parsed.is_excluded_procedure,
            delay_hours=parsed.delay_hours,
        )
        critic_findings = run_exclusion_critic(
            route=synthetic_route,
            member=member,
            payout=payout,
            chunks=retrieved_chunks,
            query=parsed.raw_text,
            line_items=parsed.line_items,
        )
        if any(f.severity == "BLOCKER" for f in critic_findings):
            blocker_reasons = [
                f"[{f.rule_code}] {f.explanation}"
                for f in critic_findings
                if f.severity == "BLOCKER"
            ]
            merged_reasons = list(payout.escalation_reasons)
            for br in blocker_reasons:
                if br not in merged_reasons:
                    merged_reasons.append(br)
            payout = payout.model_copy(
                update={"requires_human_approval": True, "escalation_reasons": merged_reasons}
            )

        markdown_table = format_deduction_ledger_markdown(
            parsed_with_member, payout, cited_sections
        )
        if critic_findings:
            critic_md = "\n".join(
                f"- **[{f.severity}] `{f.rule_code}`:** {f.explanation}"
                + (f" (`{f.chunk_id}`)" if f.chunk_id else "")
                for f in critic_findings
            )
            markdown_table = f"{markdown_table}\n\n**Critic Findings:**\n{critic_md}"

        claim_status: Literal["COMPLETED", "PENDING_APPROVAL"] = (
            "PENDING_APPROVAL" if payout.requires_human_approval else "COMPLETED"
        )
        elapsed = time.perf_counter() - t0
        latency_ms = round(elapsed * 1000.0, 2)

        metrics.observe_duration(elapsed)
        metrics.inc(
            "veritas_requests_total",
            endpoint="/v1/claims/adjudicate/pdf",
            status=claim_status,
        )
        if payout.requires_human_approval:
            metrics.inc("veritas_hitl_escalations_total")

        audit.append_event(
            thread_id=resolved_thread_id,
            request_id=req_id,
            actor_key_id=principal.key_id,
            actor_role=principal.role,
            event_type="CLAIM_PDF_ADJUDICATED",
            payload={
                "status": claim_status,
                "member_id": member.member_id,
                "policy_code": member.policy_code,
                "source_filename": file.filename or "claim.pdf",
                "payout_breakdown": payout.model_dump(mode="json"),
                "citations": [c.model_dump(mode="json") for c in cited_sections],
                "critic_findings": [f.model_dump(mode="json") for f in critic_findings],
                "approved_payout_inr": payout.approved_payout_inr,
                "requires_human_approval": payout.requires_human_approval,
                "markdown_table": markdown_table,
            },
        )
        return ClaimPdfAdjudicationResponse(
            thread_id=resolved_thread_id,
            request_id=req_id,
            status=claim_status,
            member_id=member.member_id,
            policy_code=member.policy_code,
            parsed_bill=parsed_with_member,
            deduction_ledger=payout,
            cited_sections=cited_sections,
            critic_findings=critic_findings,
            markdown_table=markdown_table,
            latency_ms=latency_ms,
        )

    @api.get("/v1/threads/{thread_id}/dossier")
    def export_thread_dossier(
        thread_id: str,
        _principal: UnderwriterPrincipal,
        format: Literal["markdown", "html"] = "markdown",
    ) -> Response:
        config = {"configurable": {"thread_id": thread_id}}
        snapshot = graph.get_state(config)
        events = audit.list_events_for_thread(thread_id)
        if not snapshot.values and not events:
            raise HTTPException(status_code=404, detail=f"Thread '{thread_id}' not found.")

        values = snapshot.values or {}
        final_answer = values.get("final_answer")
        payout = values.get("payout_breakdown")
        member_policy = values.get("member_policy")

        pdf_event = next(
            (e for e in reversed(events) if e.event_type == "CLAIM_PDF_ADJUDICATED"),
            None,
        )
        if payout is None and pdf_event is not None:
            raw_payout = pdf_event.payload.get("payout_breakdown")
            if raw_payout:
                payout = PayoutBreakdown.model_validate(raw_payout)

        if final_answer is not None:
            thread_status = "PENDING_APPROVAL" if snapshot.next else "COMPLETED"
            decision_summary = final_answer.answer
            citations = list(final_answer.citations)
            critic_findings = list(final_answer.critic_findings)
            review_status = final_answer.human_review_status
            reviewer = final_answer.reviewer
            reviewer_notes = final_answer.reviewer_notes
            escalation_reasons = list(final_answer.escalation_reasons)
            member_id = member_policy.member_id if member_policy else None
        elif pdf_event is not None:
            thread_status = str(pdf_event.payload.get("status", "COMPLETED"))
            decision_summary = str(pdf_event.payload.get("markdown_table", ""))
            citations = [
                Citation.model_validate(c) for c in pdf_event.payload.get("citations", [])
            ]
            critic_findings = [
                CriticFinding.model_validate(f)
                for f in pdf_event.payload.get("critic_findings", [])
            ]
            review_status = (
                "PENDING" if pdf_event.payload.get("requires_human_approval") else "NOT_REQUIRED"
            )
            reviewer = None
            reviewer_notes = None
            escalation_reasons = list(payout.escalation_reasons) if payout else []
            member_id = str(pdf_event.payload.get("member_id", "")) or None
        else:
            thread_status = "COMPLETED"
            decision_summary = ""
            citations = []
            critic_findings = []
            review_status = "NOT_REQUIRED"
            reviewer = None
            reviewer_notes = None
            escalation_reasons = []
            member_id = None

        memo_md = _build_decision_memo_markdown(
            thread_id=thread_id,
            thread_status=thread_status,
            decision_summary=decision_summary,
            payout=payout,
            citations=citations,
            critic_findings=critic_findings,
            review_status=review_status,
            reviewer=reviewer,
            reviewer_notes=reviewer_notes,
            escalation_reasons=escalation_reasons,
            member_id=member_id,
            events=events,
            audit_chain_valid=audit.verify_integrity(),
        )
        if format == "html":
            return HTMLResponse(
                content=_render_decision_memo_html(memo_md, thread_id),
                headers={
                    "Content-Disposition": (
                        f'attachment; filename="veritas-dossier-{thread_id}.html"'
                    )
                },
            )
        return Response(
            content=memo_md,
            media_type="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="veritas-dossier-{thread_id}.md"'
            },
        )

    @api.get("/v1/audit/{thread_id}", response_model=AuditTrailResponse)
    def get_audit_trail(
        thread_id: str,
        _principal: AdminPrincipal,
    ) -> AuditTrailResponse:
        events = audit.list_events_for_thread(thread_id)
        return AuditTrailResponse(thread_id=thread_id, events=events)

    return api


app = create_app()
