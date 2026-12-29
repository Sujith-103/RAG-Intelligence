# Phase 6 (Milestone 6.3) — Performance Benchmarking & Observability

## 1. Observability (`app/core/observability.py`, `app/core/logging.py`)

- **Correlation IDs:** HTTP middleware assigns or validates inbound `X-Request-ID` (`^[A-Za-z0-9._-]{1,64}$`), binds it to `contextvars`, injects `req=<id>` into every log line, and echoes `X-Request-ID` on every response.
- **Secret Redaction Filter:** `CorrelationAndRedactionFilter` scrubs `authorization`, `api_key`, `password`, `secret`, `access_token`, `refresh_token`, and `Bearer <token>` patterns prior to log output.
- **Operational Metrics (`GET /api/v1/health/metrics`):** Returns bounded in-process counters (`http_requests_total`, `http_errors_*xx`, `rate_limit_exceeded`, `evaluation_runs_*`, `evaluation_case_errors`) and latency summaries (`count`, `avg_ms`, `p50_ms`, `p95_ms`, `min_ms`, `max_ms`) for `http_request_ms`, `retrieval_ms`, `generation_ms`, and `evaluation_run_ms`. No secrets, tokens, or user document contents are ever recorded.
- **Database Pooling:** Added configurable `DB_POOL_SIZE` (default `5`) and `DB_MAX_OVERFLOW` (default `10`) alongside `pool_pre_ping=True` in `app/db/session.py`.

## 2. Running Synthetic Benchmarks Locally

No external downloads or live API keys are required:

```powershell
cd C:\Projects\rag-intelligence\backend
.\.venv\Scripts\python.exe scripts/run_benchmark.py --iterations 40 --docs 120
```

Outputs JSON containing `avg_ms`, `p50_ms`, `p95_ms`, `min_ms`, `max_ms`, `throughput_qps`, and `peak_memory_kb` across:
- `rrf_fusion_top5` / `rrf_fusion_top20`
- `rerank_lexical_15_to_5`
- `mmr_diversity_15_to_5`
- `context_builder_4k_chars` / `context_builder_12k_chars`
- `groundedness_lexical_heuristic`

## 3. Evidence-Based Optimization Applied

**`apply_mmr_diversity` (`app/retrieval/diversity.py`):**
- Replaced `O(k² · n)` repeated Jaccard recomputation and union-set allocation with an incremental `max_redundancy[idx]` array (`O(k · n)`) and `inter_size / (len(a) + len(b) - inter_size)`.
- Preserves identical output ordering, deterministic tie-breaking, and authorization guarantees.

## 4. Honest Limitations
- Synthetic in-process benchmarks **exclude** live PostgreSQL/pgvector HNSW query latency, PostgreSQL GIN full-text latency, embedding model inference, and LLM API network latency.
- Do not extrapolate local synthetic latencies directly to production scale.
- Live PostgreSQL + pgvector benchmarking awaits Docker Desktop daemon availability.
