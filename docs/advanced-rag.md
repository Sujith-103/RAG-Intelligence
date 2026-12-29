# Phase 5 — Advanced RAG Features

RAG Intelligence extends its Phase 3 retrieval engine and Phase 4 grounded assistant with four modular capabilities:

1. **Reranking & Diversity (Milestone 5.1)**
2. **Multi-Document Evidence Organization & Comparison (Milestone 5.2)**
3. **Persistent Conversation Memory & Summarization (Milestone 5.3)**
4. **Answer Modes, Evidence Indicators & User Defaults (Milestone 5.4)**

All features preserve strict SQL-level user/knowledge-base/document authorization and treat retrieved chunks and conversation memory as untrusted data.

---

## 1. Reranking & MMR Diversity (`app/retrieval/reranker.py`, `app/retrieval/diversity.py`)

### Reranker Architecture
- `Reranker` abstract base class accepts `(query, candidates, top_k, min_score)` and returns annotated `RetrievalChunkResult` items (`reranker`, `rerank_score`, `original_rank`, `reranked_rank`, `original_score`).
- Implementations:
  - `NoOpReranker` (`reranker_provider="none"`): pass-through preserving retrieval scores and order.
  - `LexicalOverlapReranker` (`reranker_provider="lexical"`): zero-dependency deterministic blend of query-term coverage, exact-phrase bonus, and base retrieval score.
  - `CrossEncoderReranker` (`reranker_provider="cross_encoder"`): lazy-loaded optional local model (`cross-encoder/ms-marco-MiniLM-L-6-v2` by default) from the optional `embeddings` dependency group (`uv sync --group embeddings`).
- `rerank_with_fallback(...)` catches provider errors and soft-timeout overruns, falling back safely to the original retrieval order with `metadata.fallback_reason`.
- When a caller explicitly sends `rerank=true` while `RERANKER_PROVIDER=none`, `UnifiedRetrievalService` runs `LexicalOverlapReranker` so the user toggle works without downloading PyTorch.

### Maximal Marginal Relevance (MMR)
- `apply_mmr_diversity(candidates, top_k, lambda_param)` reduces near-duplicate passages using token-set Jaccard similarity:
  $$\text{MMR}(d) = \lambda \cdot \text{rel}_{\text{norm}}(d) - (1 - \lambda) \cdot \max_{s \in S} \text{sim}(d, s)$$
- Tie-breaking is deterministic by original candidate index.

### Source Document Filtering
- `SearchRequest.document_ids` and `RAGGenerationRequest.document_ids` compile to `documents.id IN (...)` **ANDed** with `_authorized_document_clause(user_id)` in both dense pgvector and keyword FTS SQL queries. Foreign document IDs can never be returned.

---

## 2. Multi-Document Evidence & Comparison (`app/rag/evidence.py`)

- For `compare` and `summarize` answer modes, `RAGOrchestrationService` calls `organize_multi_document_evidence(...)`:
  - Deduplicates chunk IDs.
  - Groups chunks by `document_id` preserving `<document name="...">` boundaries.
  - Orders passages within each document by `chunk_index` for coherent reading order.
  - Respects `RAG_MAX_CHUNKS_IN_CONTEXT` and `RAG_MAX_CONTEXT_CHARS`.
  - Records high-overlap passage pairs across sources.
- `compare` mode instructs the LLM to organize output under `Overview`, `Common Points`, `Differences`, `Document-Specific Findings`, `Conflicts or Inconsistencies`, and `Conclusion`, citing both sides when sources disagree without arbitrarily declaring one authoritative.

---

## 3. Conversation Memory (`app/services/memory_service.py`)

- Uses existing `conversations.summary` and `conversations.summary_up_to_message_id` columns (zero schema migration required).
- Combines:
  1. Trusted system prompt (`GROUNDED_SYSTEM_PROMPT`).
  2. Bounded recent message window (`CHAT_HISTORY_MAX_MESSAGES`).
  3. Untrusted `<conversation_summary>` block sanitized against delimiter injection.
  4. Untrusted `<retrieved_context>` block.
- **Idempotency & Delta Summarization:** Skips LLM calls when total messages are below `MEMORY_SUMMARY_TRIGGER_MESSAGES` or when `summary_up_to_message_id` already matches the latest message outside the recent window. Only new older messages are summarized when extending an existing summary.
- **Failure Safety:** Provider errors preserve the existing summary and never delete message history.
- **Endpoints:**
  - `GET /api/v1/conversations/{conversation_id}/memory`
  - `POST /api/v1/conversations/{conversation_id}/memory/summarize?force=false` (rate-limited)
  - `DELETE /api/v1/conversations/{conversation_id}/memory` (clears summary only; retains messages)

---

## 4. Answer Modes, Reliability Indicators & User Settings

- **Answer Modes:** `concise`, `detailed`, `explain`, `summarize`, `compare` (validated via Pydantic `Literal`).
- **Evidence Indicators (`EvidenceIndicators`):**
  - Strictly **non-probabilistic** facts derived from verified citations and context counts: `supporting_source_count`, `distinct_document_count`, `context_chunk_count`, `citation_coverage_ratio`, `insufficient_evidence`, `potential_conflict_detected`.
  - Never labeled as confidence percentages or calibrated probabilities.
- **User Defaults (`PATCH /api/v1/auth/me/settings`):**
  - `default_answer_mode`
  - `default_rerank_enabled`
  - `default_response_length` (`short` | `balanced` | `comprehensive`)

---

## 5. Configuration Reference (`backend/.env`)

| Variable | Default | Description |
| :--- | :--- | :--- |
| `RERANKER_ENABLED` | `false` | Enable reranking by default on retrieval |
| `RERANKER_PROVIDER` | `none` | `none`, `lexical`, or `cross_encoder` |
| `RERANKER_MODEL` | `cross-encoder/ms-marco-MiniLM-L-6-v2` | Optional local cross-encoder model |
| `RERANKER_CANDIDATE_K` | `15` | Bounded candidate pool fetched before rerank/MMR |
| `RERANKER_TIMEOUT_SECONDS` | `5.0` | Soft timeout before fallback to retrieval order |
| `RERANKER_MIN_SCORE` | unset | Optional minimum score filter after reranking |
| `MMR_LAMBDA` | `0.7` | Relevance-vs-diversity trade-off (`0.0–1.0`) |
| `MEMORY_SUMMARIZATION_ENABLED` | `true` | Enable automated memory summarization |
| `MEMORY_SUMMARY_TRIGGER_MESSAGES` | `12` | Min messages before non-forced summarization |
| `MEMORY_SUMMARY_MAX_CHARS` | `1200` | Truncation bound for stored summaries |

---

## 6. Known Limitations
- `CrossEncoderReranker` is tested with an injected mock model; downloading real model weights requires installing the optional `embeddings` group.
- Conflict detection (`potential_conflict_detected`) is a transparent lexical heuristic over multi-document answers, not a factual verifier or calibrated probability.
- Summarization uses the configured LLM provider; live Groq/Ollama end-to-end runs require user API credentials.
- Live PostgreSQL + pgvector/FTS integration tests remain skipped until Docker Desktop daemon is running.
