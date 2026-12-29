# Security Overview — RAG Intelligence

## 1. Implemented Security Controls

- **Authentication:** Argon2id password hashing (`pwdlib`), constant-cost dummy verification on unknown emails, pinned JWT algorithm (`HS256`/`HS384`/`HS512`), required claims (`sub`, `type`, `jti`, `exp`), strict access/refresh token type checking, refresh token rotation with JTI revocation, and logout revocation.
- **Authorization & Tenant Isolation:** Every KB, document, chunk, conversation, memory summary, evaluation dataset, case, and run query is scoped by `owner_id`. Retrieval SQL additionally enforces `Document.owner_id == user_id` or explicit `DocumentPermission` grant. Unauthorized `document_ids` / `expected_document_ids` / `expected_chunk_ids` are rejected.
- **Fail-Fast Production Configuration:** Rejects `DEBUG=true`, short/placeholder `JWT_SECRET_KEY`, SQLite URLs, missing `POSTGRES_PASSWORD`, wildcard `CORS_ORIGINS`, wildcard/empty `TRUSTED_HOSTS`, and mock embedding provider at startup.
- **Rate Limiting:** `RateLimiter` Protocol with bounded single-instance `SlidingWindowRateLimiter` (`RATE_LIMIT_MAX_KEYS`), HTTP `429` + `Retry-After` responses, IP-keyed auth limits, user-keyed resource limits (`upload`/`retry`, `search`, `chat`, `memory`, `eval`), and spoof-resistant `X-Forwarded-For` handling gated by `TRUST_PROXY_HEADERS` + `TRUSTED_PROXY_IPS`.
- **Input & Upload Security:** Pydantic v2 strict validation, global request body size guard (`413` on oversized non-upload bodies), streaming upload size enforcement, magic-byte/content validation, PDF encryption rejection, DOCX ZIP-bomb & zip-slip guards, strict UTF-8 validation for text/MD, path traversal prevention via UUID-based storage confinement, and `TrustedHostMiddleware`.
- **Prompt Injection Defense:** Retrieved chunks, filenames, section headings, and conversation summaries are wrapped in XML delimiters with delimiter-spoofing tags escaped via `sanitize_untrusted_text()`. System prompts explicitly treat `<retrieved_context>` and `<conversation_summary>` as untrusted data.
- **Headers & Information Disclosure:** `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, restrictive `Content-Security-Policy`, `Strict-Transport-Security` (production), `Cache-Control: no-store` on `/auth/*`, disabled OpenAPI docs & metrics in production by default, generic `500` responses without stack traces, and log redaction covering Bearer tokens, passwords, secrets, DB URLs with credentials, `gsk_`/`sk-` keys, and JWT triplets.
- **Frontend Safety:** Zero unsafe DOM injection sinks (`dangerouslySetInnerHTML`, `innerHTML`, `eval`) found in `frontend/src`. Production nginx config sets CSP and security headers and hides `server_tokens`.
- **Container Hardening:** Both backend (`appuser` UID `10001`) and frontend (`nginx-unprivileged` UID `101`) run as non-root users; PostgreSQL is isolated on an internal Docker network with no public host port.

## 2. Threat Assumptions & Known Limitations

- **Token storage (`sessionStorage`):** Tokens are tab-scoped (not persisted in `localStorage`) but remain accessible to injected JavaScript if an XSS vulnerability occurred. Mitigation: strict nginx CSP, short access token TTL (30 min), React escaping. Recommended upgrade for high-sensitivity deployments: migrate refresh tokens to `HttpOnly; Secure; SameSite=Lax` cookies with CSRF double-submit protection.
- **Single-instance in-memory security state:** Rate limiting and JTI revocation reset on process restart and are not shared across multiple workers or replicas. Replace both with Redis or PostgreSQL backing before horizontal scaling.
- **No OCR / scanned PDF parsing:** Handled gracefully as an error.
- **Chunked transfer encoding:** Request body middleware validates `Content-Length` eagerly; hard body limits at the reverse proxy (`nginx.conf` / `Caddyfile`) enforce chunked limits in production.
- **Live PostgreSQL & container checks pending:** Integration tests requiring live PostgreSQL + pgvector and Docker image builds must be executed in an environment with a healthy Docker daemon / CI runner.
- **Upstream LLM data handling:** When `LLM_PROVIDER=groq` or `openai`, retrieved excerpts sent in prompts leave the local host. Use local `ollama` for strict data-residency requirements.
- **Dependency audit:** Run `pip-audit` (Python) and `npm audit` (Node) periodically in CI; review alerts before applying major version upgrades.

## 3. Production Security Checklist

1. Generate unique 48-byte `JWT_SECRET_KEY` and strong `POSTGRES_PASSWORD`.
2. Set `ENVIRONMENT=production`, `DEBUG=false`, `ENABLE_API_DOCS=false`, `METRICS_ENABLED=false`.
3. Configure exact `CORS_ORIGINS` and `TRUSTED_HOSTS` (no wildcards).
4. Serve exclusively over HTTPS (Caddy `--profile tls` or external TLS terminator).
5. Enable `TRUST_PROXY_HEADERS=true` **only** when `TRUSTED_PROXY_IPS` lists verified proxy IPs.
6. Keep PostgreSQL off public network interfaces.
7. Rotate secrets if ever suspected exposed, and never commit `.env` or private keys.
