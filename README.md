# Veritas Policy & Compliance Adjudication Agent

[![CI — Lint, Test & Eval Gate](https://github.com/ashutoshswain-dev/veritas-policy-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/ashutoshswain-dev/veritas-policy-agent/actions/workflows/ci.yml)

A production-structured **Agentic AI & Hybrid RAG** backend for enterprise policy Q&A and insurance claim adjudication. Built with **LangGraph**, **Hybrid Retrieval (Lucene-style BM25 + Dense Embeddings + Reciprocal Rank Fusion)**, **MCP SDK v2 deterministic tools**, **persistent SQLite Human-in-the-Loop (`interrupt()` / `Command(resume=...)`)**, **FastAPI SSE streaming**, and an **automated CI evaluation gate**.

## Core Capabilities

- **Structure-Aware Policy Ingestion:** Parses YAML frontmatter and Markdown heading hierarchies into deterministic, citation-ready chunks (`POL-204::0001`).
- **Hybrid Retrieval from First Principles:** Combines custom Lucene-style BM25 lexical search (preserving exact codes like `POL-204` and `1.2`) with L2-normalized cosine vector search fused via Reciprocal Rank Fusion (`k=60`) and metadata filtering.
- **Deterministic MCP v2 Tools (`src/veritas/tools/mcp_server.py`):** Exposes SQLite member policy lookups, claim history, and itemized payout adjudication over the official `mcp` v2 `MCPServer` protocol so LLMs never perform financial arithmetic.
- **Cyclic LangGraph Workflow with Durable HITL:** Routes between Policy Q&A, Claim Adjudication, and Clarification; grades retrieved evidence with a bounded query-rewrite retry loop (`max_rewrites=2`) and explicit abstention; pauses high-value (`> INR 150,000`) or disputed claims via LangGraph `interrupt()` persisted in SQLite until approved or rejected via API.
- **Runtime Citation & Policy Guardrails:** Strips hallucinated `chunk_id` citations not in the retrieved set and locks deterministic payout/escalation flags against LLM overrides.
- **FastAPI + Server-Sent Events (SSE):** Streams real-time graph node transitions (`start`, `node`, `interrupt`, `final`) alongside REST endpoints for thread inspection and underwriter sign-off.

## Measured Evaluation Results (`evals/`)

Evaluated against a **33-case golden dataset** (`evals/golden_dataset.jsonl`) spanning 13 policy Q&A queries, 4 paraphrase queries, 8 deterministic claim adjudications, and 8 out-of-scope unanswerable traps.

### Retrieval Ablation (`LocalSentenceEmbedder: all-MiniLM-L6-v2`)

| Retrieval Mode | Recall@1 | Recall@3 | Recall@5 | MRR |
| :--- | :---: | :---: | :---: | :---: |
| `bm25_only` | 0.8824 | 0.8824 | 0.8824 | 0.8824 |
| `dense_only` | 0.8235 | **1.0000** | **1.0000** | 0.9020 |
| **`hybrid_rrf`** | **0.8824** | 0.9412 | 0.9412 | **0.9118** |

### End-to-End Agent Metrics (33 Golden Cases)

| Metric | Local Semantic (`all-MiniLM-L6-v2`) | CI Baseline (`HashEmbedder`) |
| :--- | :---: | :---: |
| Citation Grounding Rate | **100.0%** (`1.0000`) | **100.0%** (`1.0000`) |
| Abstention Accuracy (8/8 traps) | **100.0%** (`1.0000`) | **100.0%** (`1.0000`) |
| False Abstention Rate | **0.0%** (`0.0000`) | **0.0%** (`0.0000`) |
| Payout Exact-Match Rate (8/8 claims) | **100.0%** (`1.0000`) | **100.0%** (`1.0000`) |
| HITL Escalation Accuracy | **100.0%** (`1.0000`) | **100.0%** (`1.0000`) |
| Overall Pass Rate | **96.97%** (`32/33`) | **96.97%** (`32/33`) |
| Latency (p50 / p95) | `6.38 ms / 108.43 ms` | `1.37 ms / 2.20 ms` |

See [`ARCHITECTURE.md`](ARCHITECTURE.md) for the full state machine diagram, design tradeoffs, and root-cause analysis of the single paraphrase miss (`PARA-03`).

## Quickstart

### 1. Local Setup (Python 3.12+)

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[semantic,dev]"
```

### 2. Run Tests, Linting & Evaluation Gate

```bash
ruff check src tests evals
pytest -v
python evals/run_eval.py --embedder local --llm rule --gate
```

### 3. Run the FastAPI Server

```bash
VERITAS_EMBEDDER=local uvicorn veritas.api.app:app --reload
```

*(Set `GEMINI_API_KEY` in `.env` to enable `GeminiAgentLLM` with `gemini-2.5-flash`; without a key, the API runs fully offline with `DeterministicRuleLLM`.)*

### 4. Example API Flow (Including Human-in-the-Loop Pause & Resume)

```bash
# 1. Policy Q&A with grounded citations
curl -s -X POST http://127.0.0.1:8000/v1/query \
  -H "Content-Type: application/json" \
  -d '{"query": "What is the ICU room rent limit in POL-204?"}' | jq

# 2. High-value claim (> INR 150,000) -> pauses at LangGraph interrupt()
curl -s -X POST http://127.0.0.1:8000/v1/query \
  -H "Content-Type: application/json" \
  -d '{
    "thread_id": "claim-demo-1",
    "query": "Adjudicate hospitalization claim for MEM-1002 on 2026-06-01 for INR 250000"
  }' | jq

# 3. Underwriter resumes the persisted checkpoint
curl -s -X POST http://127.0.0.1:8000/v1/threads/claim-demo-1/approve \
  -H "Content-Type: application/json" \
  -d '{
    "approved": true,
    "reviewer": "Senior Underwriter",
    "notes": "Hospital discharge summary verified."
  }' | jq

# 4. Stream live graph node transitions over SSE
curl -N -X POST http://127.0.0.1:8000/v1/query/stream \
  -H "Content-Type: application/json" \
  -d '{"query": "Lost suitcase compensation details?"}'
```

### 5. Run Standalone MCP v2 Server or Docker Compose

```bash
# Run MCP server over stdio
python -m veritas.tools.mcp_server

# Or launch containerized FastAPI service
docker compose up --build
```
