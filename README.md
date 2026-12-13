# Veritas Policy & Compliance Adjudication Agent (`v0.5.0`)

[![CI — Lint, Test & Eval Gate](https://github.com/ashutoshswain-dev/veritas-policy-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/ashutoshswain-dev/veritas-policy-agent/actions/workflows/ci.yml)

An enterprise-grade **Agentic AI & Hybrid RAG** backend for policy Q&A and insurance claim adjudication. Built with **LangGraph**, **Hybrid Retrieval (Lucene-style BM25 + Dense Embeddings + RRF + Reranking)**, **MCP SDK v2 deterministic tools**, **persistent SQLite Human-in-the-Loop (`interrupt()` / `Command(resume=...)`)**, **RBAC + Prompt-Injection/PII Guardrails + HMAC Hash-Chained Audit Ledger**, **Prometheus `/metrics`**, **Underwriter Workbench `/ui`**, and a **50-case CI evaluation gate**.

## Core Capabilities

- **Structure-Aware Policy Ingestion (Markdown + Multipart PDF):** Parses YAML frontmatter, Markdown headings, and PDFs (`pypdf`) into deterministic, citation-ready chunks (`POL-204::0001`). Supports live admin ingestion (`POST /v1/policies/ingest` and `POST /v1/policies/ingest/pdf`) with SHA-256 deduplication across 4 seeded policies (`POL-204`, `POL-309`, `POL-401`, `POL-502`).
- **Hybrid Retrieval + Persistent Vector Store:** Combines custom Lucene-style BM25 lexical search with L2-normalized cosine vector search cached in SQLite (`SqliteVectorStore`), fused via Reciprocal Rank Fusion (`k=60`) and second-stage reranking (`VERITAS_RERANKER=lexical|cross_encoder`).
- **True MCP SDK v2 Tool Execution:** LangGraph's `mcp_tools_node` invokes `lookup_member_policy`, `get_member_claim_history`, and `calculate_policy_payout` through an official **MCP v2 `Client`** connected to `MCPServer`, isolating all financial math from LLMs.
- **Cyclic LangGraph Workflow with Durable HITL:** Routes between Policy Q&A, Claim Adjudication, and Clarification; grades evidence with a bounded rewrite loop (`max_rewrites=2`) and abstention; pauses claims `> INR 150,000` via `interrupt()` persisted in SQLite (with strict `JsonPlusSerializer` msgpack type allowlisting) until approved or rejected.
- **Enterprise Security, Resilience & Auditability:** Role-based API key auth (`claimant`, `underwriter`, `admin`), prompt-injection blocking (`400`), sensitive government/contact PII redaction, `X-Request-ID`, per-`thread_id` concurrency-serialized `Idempotency-Key` approvals, tamper-evident HMAC-SHA256 hash-chained SQLite audit ledger (`GET /v1/audit/{thread_id}`), and LLM retry + circuit-breaker failover.
- **Observability & Underwriter UI:** Structured JSON logs, Prometheus `/metrics`, live SSE node streaming (`/v1/query/stream`), and a zero-build Underwriter Workbench at `/ui`.

## Measured Evaluation & Load Benchmarks

### 1. 50-Case Golden Evaluation (`evals/golden_dataset.jsonl` across 4 Policies)

| Metric | CI Baseline (`Hash` + `Lexical`) | Semantic (`MiniLM` + `Lexical`) | Semantic + `CrossEncoder` |
| :--- | :---: | :---: | :---: |
| Hybrid RRF R@1 / R@3 / R@5 | `0.88` / `0.92` / `0.96` | `0.88` / **`0.96`** / `0.96` | **`0.92`** / **`0.96`** / `0.96` |
| Hybrid RRF MRR | `0.9080` | `0.9200` | **`0.9333`** |
| Citation Grounding Rate | **100.0%** (`1.0000`) | **100.0%** (`1.0000`) | **100.0%** (`1.0000`) |
| Payout Exact-Match Rate | **100.0%** (`1.0000`) | **100.0%** (`1.0000`) | **100.0%** (`1.0000`) |
| HITL Escalation Accuracy | **100.0%** (`1.0000`) | **100.0%** (`1.0000`) | **100.0%** (`1.0000`) |
| Overall Pass Rate | **96.00%** (`48/50`) | **96.00%** (`48/50`) | **94.00%** (`47/50`) |
| Latency p50 / p95 | `1.75 ms` / `4.07 ms` | `6.94 ms` / `14.66 ms` | `22.57 ms` / `96.40 ms` |

### 2. Concurrent Load Test (`evals/load_test.py`)

- **Workload:** 120 requests at concurrency 8 (`POST /v1/query` with RBAC auth + HMAC audit logging)
- **Result:** **120/120 succeeded (0% error rate)** | **297.6 req/s** | **p50 `26.34 ms`** | **p95 `30.49 ms`** | **p99 `34.23 ms`**

See [`ARCHITECTURE.md`](ARCHITECTURE.md) for the state machine diagram, design tradeoffs, and error analysis.

## Quickstart

### 1. Local Setup (Python 3.12+)

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[semantic,dev]"
```

### 2. Run Lint, Tests, 50-Case Eval Gate & Load Test

```bash
ruff check src tests evals
pytest -v
python evals/run_eval.py --embedder hash --reranker lexical --llm rule --gate
python evals/load_test.py --requests 120 --concurrency 8
```

### 3. Run the FastAPI Server & Open Underwriter UI

```bash
VERITAS_EMBEDDER=local uvicorn veritas.api.app:app --reload
# Open http://127.0.0.1:8000/ui in your browser for the Underwriter Workbench
# Open http://127.0.0.1:8000/docs for interactive Swagger API docs
# Scrape http://127.0.0.1:8000/metrics for Prometheus metrics
```

Default demo RBAC keys (override via `VERITAS_API_KEYS_JSON` in production):
- `clk_claimant_demo_key` (`claimant`) — `/v1/query`, `/v1/query/stream`
- `uwk_underwriter_demo_key` (`underwriter`) — `/v1/threads/{id}`, `/v1/threads/{id}/approve`
- `adk_admin_demo_key` (`admin`) — `/v1/audit/{id}`, `/v1/policies/ingest`, `/v1/policies/ingest/pdf`

### 4. Working API Flow (With RBAC, PDF Ingestion & Durable HITL)

```bash
# 1. Policy Q&A with grounded citations
curl -s -X POST http://127.0.0.1:8000/v1/query \
  -H "Content-Type: application/json" \
  -H "X-API-Key: clk_claimant_demo_key" \
  -d '{"query": "What is the ICU room rent limit in POL-204?"}' | jq

# 2. High-value claim (> INR 150,000) -> pauses at LangGraph interrupt()
curl -s -X POST http://127.0.0.1:8000/v1/query \
  -H "Content-Type: application/json" \
  -H "X-API-Key: clk_claimant_demo_key" \
  -d '{
    "thread_id": "claim-demo-1",
    "query": "Adjudicate hospitalization claim for MEM-1002 on 2026-06-01 for INR 250000"
  }' | jq

# 3. Underwriter resumes the persisted checkpoint (idempotent & concurrency-locked)
curl -s -X POST http://127.0.0.1:8000/v1/threads/claim-demo-1/approve \
  -H "Content-Type: application/json" \
  -H "X-API-Key: uwk_underwriter_demo_key" \
  -H "Idempotency-Key: approve-demo-1" \
  -d '{
    "approved": true,
    "reviewer": "Senior Underwriter",
    "notes": "Hospital discharge summary verified."
  }' | jq

# 4. Admin inspects the HMAC hash-chained audit trail
curl -s http://127.0.0.1:8000/v1/audit/claim-demo-1 \
  -H "X-API-Key: adk_admin_demo_key" | jq
```

### 5. Run Docker Compose (`veritas-api` + `prometheus`) or Standalone MCP Server

```bash
docker compose up --build
# Or run MCP v2 server over stdio:
python -m veritas.tools.mcp_server
```
