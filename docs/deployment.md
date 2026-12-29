# Deployment, Operations & Recovery Guide — RAG Intelligence

> **Deployment status note:** Configuration files and CI workflows are ready in this repository. **No live deployment has been executed**, and container builds/runtime checks require an active Docker daemon.

## 1. Deployment Option Evaluation

| Option | Fit for RAG Intelligence | Trade-offs & Constraints |
| :--- | :--- | :--- |
| **Local Self-Hosted Docker (`docker-compose.prod.yml`)** | **Best zero-cost fit** | Full control over PostgreSQL 16 + pgvector, persistent uploads, local `BAAI/bge-small-en-v1.5` embeddings, zero monthly fees. Requires host uptime and backups. |
| **Low-Cost VPS (e.g., 2 vCPU / 4–8 GB RAM) + Caddy TLS** | **Recommended production fit** | Predictable cost, persistent disk for PostgreSQL + uploads, automatic Let's Encrypt HTTPS (`--profile tls`), supports `--workers 1` with local embeddings. |
| **Split: Managed Static Frontend + Managed PG (pgvector) + Python Container Host** | Viable with caveats | Offloads TLS/CDN and DB backups. Free/hobby Python tiers often have **512 MB RAM** (too small for PyTorch + `bge-small-en-v1.5`), sleep timeouts, and **ephemeral filesystems** (uploaded documents would be lost on restart without object storage). |
| **Free-Tier PaaS (All-in-One)** | **Not verified / generally insufficient** | Do not expect free tiers with 512 MB RAM or ephemeral disks to run PostgreSQL + pgvector + local sentence-transformers + persistent uploads reliably. |

**Estimated Resource Requirements** *(estimates only — not measured on live containers)*:
- **Without PyTorch (`INSTALL_EMBEDDINGS=false`, e.g., migrations/API tests):** ~0.5 vCPU, ~512 MB RAM (backend + DB).
- **With local `BAAI/bge-small-en-v1.5` (`INSTALL_EMBEDDINGS=true`, `--workers 1`):** 2 vCPU, **2–4 GB RAM** minimum (4 GB+ recommended if enabling optional cross-encoder reranking or concurrent ingestion).
- **Disk:** ~3–5 GB base images + PyTorch/model cache + PostgreSQL data + persistent user uploads.

## 2. Environment Configuration

1. Copy `.env.example` to `.env` (never commit `.env`):
   ```bash
   cp .env.example .env
   ```
2. Generate a strong secret:
   ```bash
   python -c "import secrets; print(secrets.token_urlsafe(48))"
   ```
3. Set mandatory production values:
   - `POSTGRES_PASSWORD` (strong unique password)
   - `JWT_SECRET_KEY` (32+ chars, no placeholder words)
   - `CORS_ORIGINS` (exact origin(s), e.g., `https://rag.example.com`; wildcard `*` rejected)
   - `TRUSTED_HOSTS` (exact hostname(s), e.g., `rag.example.com,localhost,127.0.0.1`)
   - `GROQ_API_KEY` or `OPENAI_API_KEY` (if using cloud LLM generation)
   - **Important Groq check:** Verify your configured `LLM_MODEL` against Groq's live `/openai/v1/models` endpoint before go-live (providers periodically retire model IDs such as `llama-3.3-70b-versatile`).

### Worker Count & Single-Instance Note
`backend/Dockerfile` runs Uvicorn with **`--workers 1`** intentionally:
- Local embedding models consume substantial RAM per worker process.
- Rate limiting (`SlidingWindowRateLimiter`), token revocation (`TokenRevocationStore`), and background runners (`ThreadPoolIngestionRunner`, `ThreadPoolEvaluationRunner`) are in-process.
- Move those three components to shared Redis/PostgreSQL infrastructure before increasing worker count or replica count.

### Vite Build-Time API URL
Vite embeds `VITE_API_BASE_URL` at build time. In `docker-compose.prod.yml`, `VITE_API_BASE_URL` defaults to `""` (empty) so the browser calls same-origin `/api/...`, which `frontend/nginx.conf` proxies to `http://backend:8000`. If deploying the static frontend separately from the API, rebuild the frontend image with `--build-arg VITE_API_BASE_URL=https://api.example.com`.

## 3. Running with Production Docker Compose

Development (`docker-compose.yml`, DB only) is preserved unchanged. Production uses `docker-compose.prod.yml`:

```bash
# Validate syntax & required env vars (does not start containers)
docker compose -f docker-compose.prod.yml config -q

# Build & start (runs db -> migrate -> backend -> frontend on 127.0.0.1:8080)
docker compose -f docker-compose.prod.yml up -d --build

# Check service health
docker compose -f docker-compose.prod.yml ps
```

### HTTPS via Optional Caddy Reverse Proxy (VPS)
Set `APP_DOMAIN` and `ACME_EMAIL` in `.env`, ensure DNS A/AAAA points to the VPS, set `TRUST_PROXY_HEADERS=true` and `TRUSTED_PROXY_IPS` to the Docker internal subnet/nginx IP, and start with:
```bash
docker compose -f docker-compose.prod.yml --profile tls up -d --build
```
Do **not** commit private certificates or keys. Local development uses plain HTTP (`localhost:5173` → Vite proxy → `127.0.0.1:8000`).

## 4. Safe Database Migration Workflow

- Alembic (`backend/alembic/`) is the single source of truth; `0001_initial_schema` creates the `vector` and `pgcrypto` extensions automatically.
- `docker-compose.prod.yml` runs a dedicated one-shot **`migrate`** container (`alembic upgrade head`) **before** starting `backend`, preventing multi-instance race conditions.
- **Always take a backup before upgrading production:** never run destructive reset commands (`DROP SCHEMA`, `alembic downgrade base`) on live data.
- **Rollback limitation:** Schema downgrades can be lossy if new columns/tables hold production data. Prefer rolling forward with a corrective migration or restoring the pre-migration backup snapshot.

## 5. Health Checks

- `GET /api/v1/health/live` — Lightweight process probe (zero DB/AI calls). Used by container `HEALTHCHECK`.
- `GET /api/v1/health/ready` — Readiness probe (`200` when DB reachable, `503` when DB down).
- `GET /api/v1/health` — Combined status + DB/pgvector latency + non-secret provider config summary.
- `GET /healthz` (frontend nginx) — Lightweight static server liveness probe.

## 6. Backup & Recovery Procedures

*(Reference commands — test restores on an isolated non-production instance first.)*

### PostgreSQL Backup
```bash
docker compose -f docker-compose.prod.yml exec -T db \
  pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom \
  > "backup_$(date +%Y%m%d_%H%M%S).dump"
```

### PostgreSQL Restore (isolated target)
```bash
pg_restore --clean --if-exists --no-owner -U "$POSTGRES_USER" -d "$TARGET_DB" backup_file.dump
```

### Document Storage Backup
```bash
docker run --rm -v rag-intelligence-uploads-prod:/data:ro -v "$(pwd)":/backup alpine \
  tar czf "/backup/uploads_$(date +%Y%m%d_%H%M%S).tar.gz" -C /data .
```

### Environment & Secrets Recovery
Store production `.env` values in a password manager or encrypted secrets store (never in Git). Rotating `JWT_SECRET_KEY` invalidates all active sessions cleanly (users simply sign in again).

### Deployment Rollback
1. Re-deploy the previous known-good image tag / Git commit.
2. Restore the PostgreSQL backup only if a schema migration is incompatible with the previous app version.
3. Verify `/api/v1/health/live`, `/api/v1/health/ready`, login, and search.

### Failed Ingestion Jobs & Interrupted Evaluations
- **Ingestion:** On startup, `recover_stale_documents()` marks stale `processing` documents (`> STALE_PROCESSING_TIMEOUT_MINUTES`) as `failed`. Use `POST /api/v1/documents/{doc_id}/retry` (or the Retry button in the UI) to re-run cleanly.
- **Evaluations:** Cancel stuck runs via `POST /api/v1/evaluations/runs/{run_id}/cancel` and launch a new run. Partial completed case rows remain isolated per run.

## 7. Troubleshooting

- **Backend exits on startup:** Check `ENVIRONMENT=production` validation messages (`JWT_SECRET_KEY`, `POSTGRES_PASSWORD`, `CORS_ORIGINS`, `TRUSTED_HOSTS`, `DEBUG=false`).
- **400 Invalid host header:** Add the domain/IP to `TRUSTED_HOSTS`.
- **413 Payload too large:** Ensure `MAX_UPLOAD_SIZE_MB` (backend), `client_max_body_size` (`frontend/nginx.conf`), and `max_size` (`docker/Caddyfile`) all accommodate the file plus multipart overhead.
- **SSE streaming appears buffered:** Confirm `proxy_buffering off;` in `frontend/nginx.conf` and `flush_interval -1` in `docker/Caddyfile`.
- **Slow first upload/search:** First run downloads `BAAI/bge-small-en-v1.5` into the `hf_cache` volume; subsequent restarts reuse the cache.

## 8. VPS Deployment with External Neon PostgreSQL + Groq + Caddy HTTPS

Use **`docker-compose.neon.yml`** with **`.env.neon.example`** when reusing an external Neon PostgreSQL (+ `pgvector`) database and Groq cloud LLM on a VPS (recommended: 2 vCPU, **4 GB RAM**, Ubuntu 24.04 LTS, open TCP ports `22`, `80`, `443`).

Unlike `docker-compose.prod.yml` (which isolates `backend` on an `internal`-only network with a local `db` container), `docker-compose.neon.yml`:
- Runs **no** local Postgres container (uses Neon's direct URL for one-shot `migrate` and pooled URL for `backend`).
- Attaches `migrate` and `backend` to an `egress` network so outbound TLS reaches Neon (`5432`), Groq (`api.groq.com`), and Hugging Face (`huggingface.co` on first model load).
- Terminates automatic Let's Encrypt HTTPS via Caddy (`APP_DOMAIN`, `ACME_EMAIL`) and proxies SSE streaming without buffering.

### VPS Quickstart Commands

```bash
# 1. Clone repo on the VPS
git clone https://github.com/Sujith-103/RAG-Intelligence.git
cd RAG-Intelligence

# 2. Configure production secrets (never commit .env.neon)
cp .env.neon.example .env.neon
nano .env.neon

# 3. Verify your Groq model ID is currently active
curl -sS https://api.groq.com/openai/v1/models \
  -H "Authorization: Bearer $(grep '^GROQ_API_KEY=' .env.neon | cut -d= -f2-)" | grep '"id"'

# 4. Validate Compose config & launch
docker compose --env-file .env.neon -f docker-compose.neon.yml config -q
docker compose --env-file .env.neon -f docker-compose.neon.yml up -d --build

# 5. Verify health & logs
docker compose --env-file .env.neon -f docker-compose.neon.yml ps
curl -sS https://YOUR_DOMAIN/api/v1/health/live
curl -sS https://YOUR_DOMAIN/api/v1/health/ready
```

### Operational Notes
- **Back up uploaded files:** Neon backs up database rows & vectors automatically; back up the `rag-intelligence-uploads-neon` Docker volume regularly.
- **First document upload/search:** Warms `BAAI/bge-small-en-v1.5` into `rag-intelligence-hf-cache-neon` once; subsequent restarts reuse the cache.
- **Updating later:** `git pull && docker compose --env-file .env.neon -f docker-compose.neon.yml up -d --build`.
