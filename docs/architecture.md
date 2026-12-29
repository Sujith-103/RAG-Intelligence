# Architecture — RAG Intelligence

RAG Intelligence is a modular, full-stack Retrieval-Augmented Generation (RAG) workbench designed for strict user isolation, citation-grounded answers, reproducible retrieval evaluation, and straightforward single-node or containerized deployment.

## 1. System Topology

```text
Browser (React 19 + Vite SPA)
        │  HTTPS / HTTP
        ▼
[Optional Caddy Reverse Proxy (TLS, HSTS, 25 MB limit, SSE flush)]
        │
        ▼
Frontend Container (nginx-unprivileged :8080)
  ├── Static SPA (/assets/* immutable cache, /index.html no-cache)
  └── /api/* reverse proxy (proxy_buffering off, 180s timeout)
        │
        ▼  (internal Docker network)
Backend Container (FastAPI + Uvicorn :8000, non-root appuser)
  ├── TrustedHostMiddleware + CORS + Request Size Limit + Security Headers
  ├── Rate Limiter (bounded in-memory SlidingWindowRateLimiter; Redis-ready Protocol)
  ├── Local Document Storage (persistent volume: uploads_prod)
  ├── Embedding Provider (BAAI/bge-small-en-v1.5 local CPU or mock for tests)
  ├── LLM Provider (OpenAI-compatible HTTP: Groq / Ollama / OpenAI)
  └── Thread-Pool Runners (ingestion & evaluation execution)
        │
        ▼  (internal Docker network, no public port)
PostgreSQL 16 + pgvector (persistent volume: pgdata_prod)
  ├── Relational schema (users, KBs, docs, permissions, chats, evals)
  ├── pgvector 384-dim chunk_embeddings (HNSW cosine index)
  └── PostgreSQL FTS search_tsv (GIN index)
```

## 2. Backend Modules (`backend/app/`)

| Layer | Responsibility |
| :--- | :--- |
| `api/v1/` | REST & SSE route handlers (`/health`, `/auth`, `/knowledge-bases`, `/documents`, `/retrieval`, `/conversations`, `/evaluations`). |
| `core/` | Typed Pydantic Settings (`config.py`), Argon2id/JWT auth & revocation (`security.py`), FastAPI DI (`deps.py`), rate-limiter abstraction (`rate_limit.py`), JSON error handlers (`errors.py`), secret-redacting logging (`logging.py`), and in-process metrics (`observability.py`). |
| `db/` | SQLAlchemy 2.x base (`base.py`), engine/session factory & DB health probe (`session.py`). |
| `models/` | ORM definitions for `User`, `KnowledgeBase`, `Document`, `DocumentPermission`, `DocumentChunk`, `ChunkEmbedding`, `Conversation`, `Message`, `Citation`, `EvaluationDataset`, `EvaluationDatasetItem`, `EvaluationRun`, and `EvaluationResult`. |
| `repositories/` | Parameterized, owner-scoped SQL access layer. |
| `ingestion/` | Streaming upload temp writer, content/magic-byte validator, DOCX ZIP-bomb & zip-slip guard, UUID local storage, PDF/DOCX/TXT/MD extractors, normalizer, deterministic chunker. |
| `providers/` | Independent `EmbeddingProvider` (local `sentence-transformers` or deterministic mock) and `LLMProvider` (OpenAI-compatible REST/SSE adapter for Groq, Ollama, OpenAI). |
| `retrieval/` | Permission-aware SQL dense (`pgvector` cosine distance), keyword (`websearch_to_tsquery` + `ts_rank_cd`), Reciprocal Rank Fusion (RRF), lexical/cross-encoder reranking with fallback, and MMR diversity. |
| `rag/` | XML-delimiter prompt-injection sanitizer & context budget builder (`context_builder.py`), grounding prompts & answer modes (`prompts.py`), citation extraction/validation (`citations.py`), and evidence indicators (`evidence.py`). |
| `services/` | Business orchestration: `AuthService`, `KnowledgeBaseService`, `DocumentService`, `IngestionService`, `UnifiedRetrievalService`, `RAGOrchestrationService`, `ConversationService`, `ConversationMemoryService`, `EvaluationDatasetService`, `EvaluationExecutionService`. |
| `evaluation/` | Retrieval metrics (P@K, R@K, MRR, Hit@K, nDCG@K), answer metrics (EM, token F1, lexical relevance & groundedness, citation coverage/P/R), aggregation, JSON/JSONL I/O, and synthetic benchmark runner. |

## 3. Frontend Modules (`frontend/src/`)

- `app/` — React Router configuration, TanStack QueryClient, global toast viewport.
- `components/` — `AppShell`, `ProtectedRoute`, `ThemeToggle`, `ConfirmDialog`, `DocumentStatusBadge`, `ChunkPreviewDrawer`.
- `features/assistant/` — Modular chat UI: `KnowledgeBasePicker`, `ConversationSidebar`, `MessageList`, `MessageComposer`, `CitationList`, `AdvancedControlsPanel`.
- `pages/` — `LoginPage`, `RegisterPage`, `DashboardPage`, `KnowledgeBasesPage`, `KnowledgeBaseDetailPage`, `RetrievalPlaygroundPage`, `AssistantPage`, `EvaluationPage`, `SettingsPage`.
- `services/api.ts` — Typed `fetch` client, SSE stream parser (`POST text/event-stream`), and `XMLHttpRequest` upload progress handler.
- `stores/` — Zustand stores for auth (`sessionStorage`-backed), theme (`dark`/`light`/`system`), and toasts.

## 4. Key Data Flows

### Authentication & Authorization
1. Registration hashes passwords with **Argon2id** (`pwdlib`) and issues signed JWT access (30 min default) and refresh (7 days default) tokens.
2. Login equalizes unknown-email timing with a dummy Argon2id verification.
3. Refresh rotates tokens by revoking the consumed refresh `jti`.
4. Logout revokes the active access `jti` (and matching refresh `jti` when supplied).
5. Every resource query enforces ownership (or `DocumentPermission` grant in retrieval SQL) and rejects unauthorized IDs with `404` or `422`.

### Document Ingestion Pipeline
1. Stream upload to temp file with size cap and SHA-256 hash.
2. Validate content signature, PDF encryption, DOCX ZIP-bomb/zip-slip limits, or strict UTF-8 text.
3. Reject duplicate `(knowledge_base_id, content_hash)` uploads (`409`).
4. Move atomically to `<UPLOAD_DIR>/<owner_id>/<kb_id>/<uuid4>.<ext>` and insert `pending` row.
5. `ThreadPoolIngestionRunner` claims row atomically (`pending` → `processing`), extracts/chunks/embeds outside DB transactions, commits chunks + embeddings atomically (`indexed`), or rolls back to `failed` with a sanitized message for retry.

### Retrieval & Grounded Generation Pipeline
1. Validate KB ownership/access and check user-supplied `document_ids` against authorization predicates in SQL.
2. Run dense (`pgvector` cosine distance), keyword (PostgreSQL FTS GIN), or hybrid RRF fusion.
3. Optionally apply reranking (with safe fallback on error/timeout) and MMR diversity.
4. Build bounded `<source id="N">` context with XML-delimiter sanitization; inject optional `<conversation_summary>` (also sanitized).
5. Stream or return grounded answer via OpenAI-compatible LLM adapter; validate `[N]` citations against ground-truth sources only; persist chat turn atomically only after generation succeeds.

### Conversation Memory & Evaluation
- **Memory:** `ConversationMemoryService` idempotently summarizes messages older than the short-term window into `conversations.summary`, advancing `summary_up_to_message_id` only after LLM success.
- **Evaluation:** `EvaluationExecutionService` launches `EvaluationJobExecutor` runs over owned datasets, isolates per-case errors, records retrieval/answer metrics and latencies, supports cooperative cancellation, and persists results for the Recharts dashboard.

## 5. Database Migrations

Alembic (`backend/alembic/`) is the single source of truth:
1. `0001_initial_schema` — Creates `vector` and `pgcrypto` extensions and initial schema (users, documents, chunks, embeddings, permissions, conversations, messages, citations, evaluation tables).
2. `0002_kb_and_ingestion` — Adds `knowledge_bases` and document ingestion metadata columns.
3. `0003_conversations_kb_and_archive` — Adds `knowledge_base_id` and `is_archived` to `conversations`.
4. `0004_eval_dataset_metadata` — Adds KB link and metadata columns to evaluation datasets/items.
5. `0005_eval_run_execution` — Adds run lifecycle, config, and detailed metric columns.

## 6. Deployment Topology

See [deployment.md](deployment.md) for production Compose, migration runner sequencing, reverse-proxy TLS configuration, backups, and resource estimates.
