# Veritas Underwriter Workbench (`v0.5.0`)

[![CI — Lint, Test & Eval Gate](https://github.com/ashutoshswain-dev/veritas-policy-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/ashutoshswain-dev/veritas-policy-agent/actions/workflows/ci.yml)

An enterprise-grade **Agentic AI & Hybrid RAG** platform for policy intelligence, cross-policy comparison, deterministic claim adjudication, and audit-stamped underwriter decision memos. Built with **LangGraph**, **Hybrid Retrieval (Lucene-style BM25 + Dense Embeddings + RRF + Reranking)**, **MCP SDK v2 deterministic tools**, an **Exclusion & Anomaly Critic**, **multimodal scanned-PDF vision fallback**, **persistent SQLite Human-in-the-Loop (`interrupt()` / `Command(resume=...)`)**, **RBAC + Prompt-Injection/PII Guardrails + HMAC-SHA256 Audit Ledger**, **Prometheus `/metrics`**, and a **50-case CI evaluation gate**.

## Architecture

```mermaid
flowchart LR
    U[Underwriter / Claimant] --> R[Router]
    R -->|clarify| CL[Clarify]
    R -->|policy_qa / compare| RET[Hybrid BM25 + Dense Retrieval]
    R -->|claim_adjudication| MCP[MCP Deterministic Calculator]
    MCP --> RET
    RET --> GR[Evidence Grader]
    GR -->|rewrite_query| RET
    GR -->|abstain| AB[Abstain]
    GR -->|policy_qa / compare| SYN[Grounded Synthesizer]
    GR -->|claim_adjudication| CRIT[Exclusion & Anomaly Critic]
    CRIT --> SYN
    SYN -->|"> INR 150k or BLOCKER"| HITL[HITL Underwriter Review]
    SYN -->|Standard| OUT[Response + HMAC Audit]
    HITL -->|Approved / Rejected| OUT
```

## Core Capabilities

- **Cross-Policy Comparison Matrix (`compare` intent):** Detects multi-policy comparison queries (e.g., `POL-204` vs `POL-309`), retrieves top clauses independently per policy to prevent cross-policy starvation, and synthesizes a structured Markdown comparison table with exact `chunk_id` citations in every row.
- **Digital & Scanned Claim Bill PDF Adjudication (`POST /v1/claims/adjudicate/pdf`):** Deterministically extracts member ID, policy code, claim date, room category/days/rate, and itemized charges from medical invoice PDFs, runs them through `calculate_claim_payout`, and renders an itemized deduction ledger directly in `/ui`. When `pypdf` extracts `< 20` characters (scanned/image-only PDFs), falls back to page rendering + Gemini multimodal vision when `GEMINI_API_KEY` is configured (raising an actionable `ValueError` offline).
- **Multi-Agent Exclusion & Anomaly Critic (`exclusion_critic`):** Cross-examines claims against retrieved exclusion clauses, 30-day initial waiting vs. emergency accident waiver, 24-month PED waiting periods, sub-limit breaches, and duplicate/anomalous line items. `BLOCKER` findings automatically escalate eligible claims to HITL review even below INR 1,50,000.
- **Signed HMAC-SHA256 Underwriter Decision Dossiers (`GET /v1/threads/{thread_id}/dossier`):** Exports downloadable Markdown or HTML Underwriter Decision Memos containing the claim decision, itemized payout math, cited policy clauses, Critic Findings, HITL reviewer approval metadata, and the latest HMAC-SHA256 `event_hash` from `AuditLedger`.
- **Structure-Aware Policy Ingestion & Hybrid Retrieval:** Parses YAML frontmatter, Markdown headings, and PDFs (`POL-204`, `POL-309`, `POL-401`, `POL-502`, plus live admin uploads via `/v1/policies/ingest` and `/v1/policies/ingest/pdf`) into citation-ready chunks indexed in `SqliteVectorStore` + BM25 + RRF (`k=60`) + reranking.
- **True MCP SDK v2 Deterministic Tools:** Executes `lookup_member_policy`, `get_member_claim_history`, and `calculate_policy_payout` through an official MCP v2 `Client`/`MCPServer`, keeping financial math isolated from LLMs.
- **Enterprise Security, Guardrails & Observability:** Role-based API key auth (`claimant`, `underwriter`, `admin`), prompt-injection blocking (`400`), PII redaction, `X-Request-ID`, `Idempotency-Key` approval serialization, tamper-evident HMAC-SHA256 audit ledger (`GET /v1/audit/{thread_id}`), Prometheus `/metrics`, `/healthz`, SSE streaming (`/v1/query/stream`), and the `/ui` Underwriter Workbench.

## Measured Evaluation, Test & Load Benchmarks

### 1. Test Suite & 50-Case Golden Evaluation (`evals/golden_dataset.jsonl`)

- **Test Suite:** **54 passed** (`pytest -q`) covering unit, integration, security/RBAC, HMAC tamper detection, cross-policy comparison, claim-bill PDF adjudication, exclusion critic escalation, and scanned-PDF vision fallback.
- **CI Regression Gate (`--embedder hash --llm rule --gate`):**

| Metric | CI Baseline (`Hash` + `Lexical`) | Semantic (`MiniLM` + `Lexical`) | Semantic + `CrossEncoder` |
| :--- | :---: | :---: | :---: |
| Hybrid RRF R@1 / R@3 / R@5 | `0.88` / `0.92` / `0.96` | `0.88` / **`0.96`** / `0.96` | **`0.92`** / **`0.96`** / `0.96` |
| Hybrid RRF MRR | `0.9080` | `0.9200` | **`0.9333`** |
| Citation Grounding Rate | **100.0%** (`1.0000`) | **100.0%** (`1.0000`) | **100.0%** (`1.0000`) |
| Payout Exact-Match Rate | **100.0%** (`1.0000`) | **100.0%** (`1.0000`) | **100.0%** (`1.0000`) |
| HITL Escalation Accuracy | **100.0%** (`1.0000`) | **100.0%** (`1.0000`) | **100.0%** (`1.0000`) |
| Overall Pass Rate | **96.00%** (`48/50`) | **96.00%** (`48/50`) | **94.00%** (`47/50`) |
| Latency p50 / p95 | `2.02 ms` / `4.24 ms` | `6.94 ms` / `14.66 ms` | `22.57 ms` / `96.40 ms` |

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

### 2. Run Lint, Tests & 50-Case Eval Gate

```bash
ruff check src tests evals
pytest -v
python evals/run_eval.py --embedder hash --llm rule --gate
```

### 3. Run Local Uvicorn Server & Open Underwriter UI

```bash
VERITAS_EMBEDDER=local uvicorn veritas.api.app:app --reload
# Open http://127.0.0.1:8000/ui for the Underwriter Workbench
# Open http://127.0.0.1:8000/docs for interactive Swagger API docs
# Check http://127.0.0.1:8000/healthz and http://127.0.0.1:8000/metrics
```

Default demo RBAC keys (override via `VERITAS_API_KEYS_JSON` in production):
- `clk_claimant_demo_key` (`claimant`) — `/v1/query`, `/v1/query/stream`, `/v1/claims/adjudicate/pdf`
- `uwk_underwriter_demo_key` (`underwriter`) — `/v1/threads/{id}`, `/v1/threads/{id}/approve`, `/v1/threads/{id}/dossier`
- `adk_admin_demo_key` (`admin`) — `/v1/audit/{id}`, `/v1/policies/ingest`, `/v1/policies/ingest/pdf`

### 4. Run with Docker Compose (Production Container)

```bash
docker compose up --build
```

Configures the non-root `veritas-api` container on port `8000` with persistent named SQLite volumes (`veritas_state.db`, `veritas_vectors.db`, `veritas_audit.db`), `/healthz` healthcheck, and `GEMINI_API_KEY` / `VERITAS_EMBEDDER` pass-through.

### 5. Working API Flow (Comparison, HITL & Dossier Export)

```bash
# 1. Cross-policy comparison matrix with chunk_id citations
curl -s -X POST http://127.0.0.1:8000/v1/query \
  -H "Content-Type: application/json" \
  -H "X-API-Key: clk_claimant_demo_key" \
  -d '{"query": "Compare waiting periods and caps between POL-204 and POL-309"}' | jq

# 2. High-value or BLOCKER claim -> pauses at LangGraph interrupt()
curl -s -X POST http://127.0.0.1:8000/v1/query \
  -H "Content-Type: application/json" \
  -H "X-API-Key: clk_claimant_demo_key" \
  -d '{
    "thread_id": "claim-demo-1",
    "query": "Adjudicate hospitalization claim for MEM-1002 on 2026-06-01 for INR 250000"
  }' | jq

# 3. Underwriter approves & exports signed HMAC-SHA256 Decision Memo
curl -s -X POST http://127.0.0.1:8000/v1/threads/claim-demo-1/approve \
  -H "Content-Type: application/json" \
  -H "X-API-Key: uwk_underwriter_demo_key" \
  -H "Idempotency-Key: approve-demo-1" \
  -d '{"approved": true, "reviewer": "Senior Underwriter", "notes": "Verified."}' | jq

curl -s "http://127.0.0.1:8000/v1/threads/claim-demo-1/dossier?format=markdown" \
  -H "X-API-Key: uwk_underwriter_demo_key"
```
