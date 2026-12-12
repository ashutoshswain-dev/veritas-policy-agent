# Architecture & Design Tradeoffs — Veritas Policy Agent

## 1. Design Philosophy

Enterprise policy and claims adjudication cannot rely on a linear `retrieve -> prompt -> answer` RAG chain:
1. **Exact policy codes vs. natural paraphrases** require combining lexical and dense retrieval.
2. **Financial math and eligibility rules** must never be delegated to a probabilistic LLM.
3. **High-stakes payouts (> INR 150,000 or disputed PEDs)** require a durable **Human-in-the-Loop (HITL)** gate that survives API process restarts.
4. **Hallucination control** requires both runtime citation verification and an automated CI evaluation gate.

## 2. Cyclic LangGraph State Machine

```text
START
  |
  v
[router] --- (clarify) ----------------------> [clarify] ---> END
  |  \
  |   \-- (claim_adjudication) --> [mcp_tools] --+
  |                                              v
  +------ (policy_qa) -----------------------> [retrieve]
                                                 ^   |
                                                 |   v
                                    [rewrite_query] [grade_evidence]
                                        ^   (max 2)   |     |
                                        |             |     +-- (exhausted & no payout) --> [abstain] --> END
                                        +---(retry)---+
                                                      | (relevant)
                                                      v
                                                [synthesize] --- (standard) --> END
                                                      |
                                             (payout > INR 150k
                                              or disputed PED)
                                                      v
                                               [human_review]  <-- LangGraph interrupt() persisted to SQLite
                                                      |            Resumed via POST /v1/threads/{id}/approve
                                                      v
                                                     END
```

## 3. Key Engineering Decisions & Tradeoffs

### A. Structure-Aware Chunking vs. Fixed-Size Character Splitting
- Markdown policies are parsed by YAML frontmatter (`doc_id`, `category`) and a heading stack (`#` -> `##` -> `###`).
- Every chunk stores `raw_text` alongside a contextualized `text` header (`[POL-204] Veritas Health Shield | Section 1 > 1.2 ...`), preventing orphaned rules from losing their policy code or section title.
- Deterministic IDs (`POL-204::0001`) sorted by filename make `Recall@k` and `MRR` 100% reproducible across commits.

### B. Custom Lucene-Style BM25 + Cosine Vector Search + RRF
- **Small-corpus IDF fix:** Standard Okapi BM25 collapses to `0.0` when a term appears in half of a small corpus (`N=2, df=1`). Implementing Lucene's non-negative IDF `ln(1 + (N - df + 0.5) / (df + 0.5))` guarantees positive lexical discrimination at any corpus size.
- **Why RRF over raw score averaging:** BM25 scores are unbounded positive floats while cosine similarities lie in `[-1, 1]`. Reciprocal Rank Fusion (`sum(w / (60 + rank))`) is scale-invariant and deterministic.
- **Metadata pre-filtering:** Filtering eligible chunk indices by `doc_id` after computing corpus-wide IDF prevents cross-policy leakage (e.g., applying `POL-309` travel deductibles to a `POL-204` health claim).

### C. Deterministic MCP v2 Tool Boundary & Non-Bypassable Guardrails
- Member lookups (`lookup_member_policy`), claim history (`get_member_claim_history`), and itemized payout math (`calculate_policy_payout`) live in deterministic Python + SQLite exposed over the official **MCP SDK v2 (`MCPServer`)**.
- In `synthesize_node`, two post-generation invariants are enforced in code:
  1. Any cited `chunk_id` not present in `state["retrieved_chunks"]` is stripped.
  2. `approved_payout_inr` and `requires_human_approval` from the deterministic calculator cannot be overridden by the LLM output.

### D. Durable HITL Checkpointing
- `SqliteSaver` persists thread snapshots across server restarts (`tests/integration/test_api_hitl.py::test_hitl_interrupt_persists_across_app_restart_and_approves`).
- Attempting to approve an already-completed or non-paused thread returns HTTP `409 Conflict`.

## 4. Honest Error Analysis (Eval Case `PARA-03`)

Across the 33-case golden suite (`evals/local_semantic_report.json`), **32/33 cases pass (96.97%)**. The single failure is intentionally preserved and documented:
- **Query (`PARA-03`):** *"Do senior policyholders pay an extra percentage on medical bills?"*
- **Expected:** `POL-204::0002` (Senior citizen 15% co-payment).
- **Observed (Rule LLM mode):** Hybrid retrieval ranks `POL-309::0004` (*Overseas Emergency Medical*) and `POL-204::0006` above `POL-204::0002` in top-2 citations because the deterministic lexical overlap grader accepted weak overlap (`"medical"` + `"pay"`) on the first pass instead of triggering `rewrite_query`.
- **Planned Production Fix:** Add a lightweight cross-encoder reranker (e.g., `ms-marco-MiniLM-L-6-v2`) after RRF top-10 candidate generation and run `GeminiAgentLLM` for semantic relevance grading.
