# Architecture & Design Tradeoffs — Veritas Policy Agent (`v0.4.0`)

## 1. Design Philosophy

Enterprise policy and claims adjudication cannot rely on a linear `retrieve -> prompt -> answer` RAG chain:
1. **Exact policy codes vs. natural paraphrases** require combining lexical and dense retrieval with second-stage reranking.
2. **Financial math and eligibility rules** must never be delegated to a probabilistic LLM—all adjudication runs through deterministic **MCP SDK v2** tools.
3. **High-stakes payouts (> INR 150,000 or disputed PEDs)** require a durable **Human-in-the-Loop (HITL)** gate persisted to SQLite that survives server restarts.
4. **Enterprise governance** requires RBAC (`claimant` / `underwriter` / `admin`), prompt-injection & PII guardrails, durable `Idempotency-Key` approvals, and an immutable audit ledger.

## 2. Cyclic LangGraph State Machine

```text
HTTP Request (X-API-Key + X-Request-ID -> Prompt-Injection Check -> PII Redaction)
  |
  v
[router] --- (clarify) ------------------------> [clarify] ---> END
  |  \
  |   \-- (claim_adjudication) --> [mcp_tools] (MCP v2 Client -> MCPServer) --+
  |                                                                           v
  +------ (policy_qa) --------------------------------------------------> [retrieve]
                                                                            ^   |
                                                                            |   v
                                                              [rewrite_query] [grade_evidence]
                                                                 ^  (max 2)    |     |
                                                                 |             |     +-- (exhausted & no payout) --> [abstain] --> END
                                                                 +---(retry)---+
                                                                               | (relevant)
                                                                               v
                                                                         [synthesize] (citation & HITL guardrail lock)
                                                                               |
                                                                      (payout > INR 150k)
                                                                               v
                                                                        [human_review]  <-- LangGraph interrupt() persisted to SQLite
                                                                               |            Resumed via POST /v1/threads/{id}/approve
                                                                               v
                                                                              END  --> AuditLedger + Prometheus /metrics
```

## 3. Key Engineering Decisions & Tradeoffs

- **Lucene-Style BM25 + `SqliteVectorStore` + RRF + Reranker:** Fixes small-corpus BM25 IDF collapse, persists document vectors across restarts (`call_count == 0` on reload), fuses ranks via RRF (`k=60`), and supports second-stage reranking via `VERITAS_RERANKER=lexical|cross_encoder`.
- **True MCP v2 Client Boundary:** `MCPToolRunner` invokes `lookup_member_policy` and `calculate_policy_payout` over the official `mcp` v2 `Client`/`MCPServer` protocol.
- **Durable State & Idempotency:** LangGraph checkpoints (`SqliteSaver`), policy ingestion hashes (`PolicyCorpusManager`), audit events (`AuditLedger`), and `Idempotency-Key` approval responses all persist in SQLite.
- **Resilience:** `ResilientAgentLLM` wraps `GeminiAgentLLM` with bounded exponential backoff retries and a thread-safe circuit breaker that degrades gracefully to `DeterministicRuleLLM` on upstream outages.

## 4. Honest Error Analysis (50-Case Golden Eval)

Across the 50-case golden suite (`48/50` passing, **96.00%**):
1. **`PARA-03`** (*"Do senior policyholders pay an extra percentage on medical bills?"*): Under rule-only lexical grading, weak overlap (`"medical"` + `"pay"`) accepted `POL-309::0004` before triggering `rewrite_query`. Fixed in semantic mode via `VERITAS_RERANKER=cross_encoder` + `GeminiAgentLLM`.
2. **`TRAP-15`** (*"What is the baggage weight limit for domestic cargo freighters?"*): Lexical overlap on `"baggage"` + `"limit"` matched `POL-309::0003` (passenger checked baggage) instead of abstaining. Requires semantic NLI/LLM relevance grading to distinguish commercial cargo freighters from passenger travel baggage.
