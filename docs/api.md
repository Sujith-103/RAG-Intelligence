# API Reference — RAG Intelligence (`v1`)

Base path: `/api/v1` (configurable via `API_V1_PREFIX`).  
OpenAPI UI (`/api/v1/docs`, `/api/v1/redoc`, `/api/v1/openapi.json`) is enabled in development/testing and **disabled by default in production** (`ENABLE_API_DOCS=false`).

## Standard Error Format

All errors return sanitized JSON with a correlation `X-Request-ID` header:

```json
{
  "error": {
    "code": "rate_limit_exceeded",
    "message": "Too many requests. Please try again later.",
    "details": null
  }
}
```

## Authentication & Rate Limiting

- Protected endpoints require `Authorization: Bearer <access_token>`.
- Auth endpoints return `Cache-Control: no-store` and `Pragma: no-cache`.
- Exceeding limits returns `429 Too Many Requests` with a `Retry-After` header.
- Auth scopes (`register`, `login`, `refresh`) are keyed by client IP; authenticated scopes (`upload`/`retry`, `search`, `chat`, `memory`, `eval`) are keyed by authenticated user ID.

## Endpoints

### Health & Observability

| Method | Path | Auth | Notes |
| :--- | :--- | :--- | :--- |
| `GET` | `/health/live` | Public | Lightweight process liveness check (no DB or provider calls). |
| `GET` | `/health` | Public | Service status, live DB/pgvector probe, non-secret provider summary. |
| `GET` | `/health/ready` | Public | `200` when DB reachable, `503` otherwise. |
| `GET` | `/health/metrics` | Public* | Bounded in-process counters/latencies (*returns `404` in production unless `METRICS_ENABLED=true`). |

### Authentication (`/auth`)

| Method | Path | Auth | Rate Limit | Description |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/auth/register` | Public | `auth` (IP) | Register user (Argon2id), returns JWT pair (`201`). |
| `POST` | `/auth/login` | Public | `auth` (IP) | Authenticate email/password, returns JWT pair (`200`). |
| `POST` | `/auth/refresh` | Public | `auth` (IP) | Rotate refresh token (revokes consumed `jti`). |
| `POST` | `/auth/logout` | Bearer | — | Revoke current access token (+ optional refresh token). |
| `GET` | `/auth/me` | Bearer | — | Retrieve authenticated user profile. |
| `PATCH` | `/auth/me/settings` | Bearer | — | Update theme, retrieval defaults, answer mode preferences. |

### Knowledge Bases (`/knowledge-bases`)

| Method | Path | Auth | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/knowledge-bases` | Bearer | Create knowledge base (`201`). |
| `GET` | `/knowledge-bases` | Bearer | List user-owned knowledge bases with document counts. |
| `GET` | `/knowledge-bases/{kb_id}` | Bearer | Retrieve KB details (`404` if not owned). |
| `PATCH` | `/knowledge-bases/{kb_id}` | Bearer | Update KB name or description. |
| `DELETE` | `/knowledge-bases/{kb_id}` | Bearer | Cascade delete KB, documents, chunks, embeddings, and stored files (`204`). |

### Documents (`/knowledge-bases/{kb_id}/documents`, `/documents`)

| Method | Path | Auth | Rate Limit | Description |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/knowledge-bases/{kb_id}/documents` | Bearer | `upload` (user) | Multipart upload (PDF/DOCX/TXT/MD, max `MAX_UPLOAD_SIZE_MB`, returns `202`). |
| `GET` | `/knowledge-bases/{kb_id}/documents` | Bearer | — | Paginated list (`page`, `page_size<=100`, `status`, `source_type`, `search`). |
| `GET` | `/documents/{doc_id}` | Bearer | — | Document metadata and processing status. |
| `GET` | `/documents/{doc_id}/status` | Bearer | — | Lightweight polling endpoint. |
| `GET` | `/documents/{doc_id}/chunks` | Bearer | — | Paginated chunks and provenance metadata. |
| `POST` | `/documents/{doc_id}/retry` | Bearer | `upload` (user) | Retry `failed` or stale `processing` document (`202`). |
| `DELETE` | `/documents/{doc_id}` | Bearer | — | Delete document, chunks, embeddings, and disk file (`204`). |

### Retrieval (`/knowledge-bases/{kb_id}/search`)

| Method | Path | Auth | Rate Limit | Description |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/knowledge-bases/{kb_id}/search` | Bearer | `search` (user) | Permission-aware `dense`, `keyword`, or `hybrid` RRF search with optional reranking, MMR, and `document_ids` filter. |

### Conversations & RAG Chat (`/conversations`)

| Method | Path | Auth | Rate Limit | Description |
| :--- | :--- | :--- | :--- | :--- |
| `POST` | `/conversations` | Bearer | — | Create KB-linked conversation (`201`). |
| `GET` | `/conversations` | Bearer | — | Paginated conversations (`include_archived`, `page`, `page_size<=100`). |
| `GET` | `/conversations/{id}` | Bearer | — | Conversation details + recent messages & citations. |
| `PATCH` | `/conversations/{id}` | Bearer | — | Rename, archive, or switch KB. |
| `DELETE` | `/conversations/{id}` | Bearer | — | Delete conversation and cascade messages/citations (`204`). |
| `GET` | `/conversations/{id}/messages` | Bearer | — | Paginated message history. |
| `POST` | `/conversations/{id}/messages` | Bearer | `chat` (user) | Non-streaming grounded RAG turn (`201`). |
| `POST` | `/conversations/{id}/messages/stream` | Bearer | `chat` (user) | SSE streaming (`message_start`, `token`, `citation`, `message_complete`, `error`). |
| `GET` | `/conversations/{id}/memory` | Bearer | — | Retrieve persisted conversation summary. |
| `POST` | `/conversations/{id}/memory/summarize` | Bearer | `memory` (user) | Idempotently summarize older turns into memory (`?force=true` optional). |
| `DELETE` | `/conversations/{id}/memory` | Bearer | — | Clear summary without deleting message history. |

### Evaluation (`/evaluations`)

| Method | Path | Auth | Rate Limit | Description |
| :--- | :--- | :--- | :--- | :--- |
| `POST` / `GET` | `/evaluations/datasets` | Bearer | — | Create or list user-owned datasets. |
| `GET` / `PATCH` / `DELETE` | `/evaluations/datasets/{id}` | Bearer | — | Manage a dataset. |
| `POST` / `GET` | `/evaluations/datasets/{id}/cases` | Bearer | — | Add or list ground-truth test cases (verifies ownership of `expected_document_ids`/`expected_chunk_ids`). |
| `PATCH` / `DELETE` | `/evaluations/datasets/{id}/cases/{case_id}` | Bearer | — | Update or delete a case. |
| `POST` | `/evaluations/datasets/{id}/import` | Bearer | — | Atomic validated JSON/JSONL import. |
| `GET` | `/evaluations/datasets/{id}/export` | Bearer | — | Export dataset (`?format=json|jsonl`). |
| `GET` | `/evaluations/overview` | Bearer | — | Dashboard counts and latest run summary. |
| `POST` / `GET` | `/evaluations/runs` | Bearer | `eval` (user) on `POST` | Launch (`202`) or list evaluation runs. |
| `GET` | `/evaluations/runs/{id}` | Bearer | — | Run status, config, and aggregate metrics. |
| `GET` | `/evaluations/runs/{id}/results` | Bearer | — | Paginated per-case results. |
| `POST` | `/evaluations/runs/{id}/cancel` | Bearer | — | Request cooperative cancellation. |
