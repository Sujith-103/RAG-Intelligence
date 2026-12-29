# RAG Intelligence — Personal Knowledge Assistant

A modular, production-oriented Retrieval-Augmented Generation (RAG) workbench built with **FastAPI**, **PostgreSQL 16 + pgvector**, **React 19**, **TypeScript**, **Vite**, **Tailwind CSS**, and **Recharts**.

> **Status:** **Phases 0–7 Development Complete** — Automated backend/frontend verification suites pass and deployment/CI infrastructure is ready. **Live container builds, PostgreSQL/pgvector integration tests, and live cloud deployment have NOT been executed yet** (Docker daemon was unresponsive locally; see [docs/deployment.md](docs/deployment.md)).

---

## Key Features

- **Authentication & Isolation (Phase 1):** Argon2id password hashing, JWT access/refresh tokens with rotation and revocation, protected routes, strict owner-scoped data access, dark/light/system themes.
- **Knowledge Bases & Ingestion (Phase 2):** Multi-KB CRUD, streaming PDF/DOCX/TXT/Markdown validation (magic bytes, DOCX ZIP-bomb & zip-slip guards, UTF-8 checks), duplicate hash detection, deterministic chunking, local `BAAI/bge-small-en-v1.5` (384-dim) embeddings, background status tracking, retry & cleanup.
- **Hybrid Retrieval (Phase 3):** Permission-aware SQL dense search (`pgvector`), keyword search (PostgreSQL FTS GIN), hybrid Reciprocal Rank Fusion (RRF), configurable top-K, similarity threshold, and document filters.
- **Grounded AI Assistant (Phase 4):** OpenAI-compatible provider layer (Groq / Ollama / OpenAI), inline validated `[N]` citations with source metadata/excerpts, conversation persistence, real SSE streaming, and safe provider failure handling.
- **Advanced RAG (Phase 5):** Optional reranking with fallback, MMR diversity, answer modes (`concise`, `detailed`, `explain`, `summarize`, `compare`), multi-document reasoning, conflict/evidence indicators, and idempotent conversation memory summarization.
- **Evaluation & Performance (Phase 6):** Ground-truth datasets (JSON/JSONL import/export), retrieval metrics (P@K, R@K, MRR, Hit@K, nDCG@K), answer metrics (EM, F1, lexical groundedness, citation coverage/P/R), background evaluation runs with cancellation, Recharts dashboard, request correlation IDs, operational metrics, and synthetic CLI benchmarks.
- **Production Readiness (Phase 7):** Fail-fast production config validation, `TrustedHostMiddleware`, request size limits, bounded rate limiting with safe proxy header handling, security headers (CSP, HSTS, auth `no-store`), `/health/live`, secret/DB-URL log redaction, production Dockerfiles, `docker-compose.prod.yml`, optional Caddy TLS template, GitHub Actions CI workflow, and complete docs.

---

## Project Layout

```text
rag-intelligence/
├── .github/workflows/ci.yml # Backend, PG+pgvector integration, Frontend & Container CI
├── backend/
│   ├── app/                 # FastAPI app, core, db, models, ingestion, providers, retrieval, rag, eval, services
│   ├── alembic/             # Linear migrations 0001 -> 0005 (creates vector + pgcrypto)
│   ├── scripts/             # Synthetic CLI benchmark (run_benchmark.py)
│   ├── tests/               # Unit, API, security hardening & guarded PG integration tests
│   ├── Dockerfile           # Non-root Python 3.12 + uv production image
│   ├── .dockerignore
│   ├── pyproject.toml / uv.lock
│   └── .env.example
├── frontend/
│   ├── src/                 # React 19 SPA (pages, components, features/assistant, services, stores, test)
│   ├── Dockerfile           # Multi-stage Node 22 build -> nginx-unprivileged runtime
│   ├── nginx.conf           # SPA fallback, /api/ SSE proxy, CSP & security headers
│   ├── .dockerignore
│   ├── package.json / package-lock.json
│   └── .env.example
├── docker/
│   ├── init-db.sql          # Enables vector and pgcrypto extensions
│   └── Caddyfile            # Optional HTTPS reverse-proxy template (--profile tls)
├── docs/
│   ├── architecture.md      # System topology, modules, data flows & migrations
│   ├── api.md               # Complete v1 endpoint reference
│   ├── deployment.md        # Deployment options, Compose prod, backups & recovery
│   ├── security.md          # Security controls, threat model & checklist
│   ├── retrieval.md
│   ├── rag-generation.md
│   ├── chat-and-streaming.md
│   ├── advanced-rag.md
│   ├── evaluation.md
│   └── performance-benchmarking.md
├── docker-compose.yml       # Local development PostgreSQL 16 + pgvector
├── docker-compose.prod.yml  # Production stack (db -> migrate -> backend -> frontend + optional caddy)
└── .env.example             # Root Compose environment template (no secrets)
```

---

## Prerequisites

- **Python 3.12** managed with **uv**
- **Node.js 20+** (CI/Docker use **Node 22 LTS**) and **npm**
- **Docker Desktop / Docker Engine** with Compose v2 for PostgreSQL 16 + pgvector and container deployment

---

## Local Development Quick Start (Windows PowerShell)

### 1. Environment variables
```powershell
cd C:\Projects\rag-intelligence
Copy-Item .env.example .env
Copy-Item backend\.env.example backend\.env
```
Edit `.env` and `backend\.env` with a strong local `POSTGRES_PASSWORD` and optional persistent `JWT_SECRET_KEY`:
```powershell
.\backend\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

### 2. Start PostgreSQL 16 + pgvector
```powershell
docker compose up -d db
docker compose ps
```

### 3. Backend setup, migrations & server
```powershell
cd backend
uv sync --python 3.12 --group dev
# Optional: install PyTorch + sentence-transformers for real BAAI/bge-small-en-v1.5 embeddings
uv sync --python 3.12 --group dev --group embeddings

.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```
- OpenAPI Docs (dev only): `http://127.0.0.1:8000/api/v1/docs`
- Health / Liveness: `http://127.0.0.1:8000/api/v1/health/live` · `/api/v1/health` · `/api/v1/health/ready`

### 4. Frontend setup & dev server
```powershell
cd frontend
npm ci
npm run dev
```
App URL: `http://localhost:5173` (Vite proxies `/api` → `http://127.0.0.1:8000`).

---

## Verification & Testing

```powershell
# Backend lint, syntax, unit/API/security tests & migration check
cd C:\Projects\rag-intelligence\backend
.\.venv\Scripts\ruff.exe check app tests scripts alembic
.\.venv\Scripts\python.exe -m compileall -q app tests scripts alembic
.\.venv\Scripts\pytest.exe -v
.\.venv\Scripts\alembic.exe heads

# PostgreSQL + pgvector integration tests (requires running PostgreSQL)
$env:RUN_INTEGRATION_TESTS = "1"
.\.venv\Scripts\pytest.exe -m integration -v

# Synthetic in-process performance benchmark
.\.venv\Scripts\python.exe scripts\run_benchmark.py --iterations 40 --docs 120

# Frontend typecheck, tests & production build
cd C:\Projects\rag-intelligence\frontend
npm run typecheck
npm test
npm run build
```

---

## Optional LLM Providers

- **Ollama (local, zero API key):** Set `LLM_PROVIDER=ollama`, `LLM_MODEL=qwen2.5:3b` (or any pulled model), and `OLLAMA_BASE_URL=http://localhost:11434` in `backend/.env`.
- **Groq / OpenAI (cloud):** Set `LLM_PROVIDER=groq` + `GROQ_API_KEY` (or `LLM_PROVIDER=openai` + `OPENAI_API_KEY`).

## Known Verification Limitations

- **Real BGE embeddings (`BAAI/bge-small-en-v1.5`):** Not yet verified locally (`sentence-transformers` / `torch` are optional and not installed).
- **Live PostgreSQL 16 + pgvector:** Integration tests (`test_postgres_integration.py`, `test_pgvector_retrieval_integration.py`) remain blocked until Docker Desktop's WSL2 engine or a live PostgreSQL instance is running.
- **Authenticated database-backed browser E2E:** Blocked on live PostgreSQL (verified with mocked APIs via Vitest).
- **Groq / OpenAI live API calls:** Not verified because no API keys are configured locally (live OpenAI-compatible generation, SSE streaming, compare mode, prompt-injection resistance, and summarization were verified against local Ollama `qwen2.5:3b`).

---

## Production Docker Deployment & Docs

See [docs/deployment.md](docs/deployment.md) for:
- `docker-compose.prod.yml` (`db` → `migrate` → `backend` → `frontend`, plus optional `--profile tls` Caddy proxy)
- Deployment option comparison & resource estimates
- Backup, restore, migration, and rollback procedures

Full documentation: [Architecture](docs/architecture.md) · [API Reference](docs/api.md) · [Deployment Guide](docs/deployment.md) · [Security Overview](docs/security.md) · [Evaluation](docs/evaluation.md) · [Performance Benchmarking](docs/performance-benchmarking.md)
