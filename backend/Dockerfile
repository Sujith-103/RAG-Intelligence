# Multi-stage production Dockerfile for RAG Intelligence FastAPI backend.
# Note: Build context must be ./backend
#
# Worker count guidance:
#   Default is --workers 1 because:
#   1) Local BAAI/bge-small-en-v1.5 embeddings load into RAM per worker (~0.5-1.0 GB with PyTorch).
#   2) Rate limiting, token revocation, and thread-pool ingestion/evaluation runners are in-process.
#   Scale horizontally ONLY after moving rate limiting, revocation, and job execution to Redis/DB.

FROM python:3.12-slim AS builder

# Pin UV_IMAGE_TAG (e.g., digest or exact release supporting uv.lock revision 5) for strict immutability.
ARG UV_IMAGE_TAG=latest
COPY --from=ghcr.io/astral-sh/uv:${UV_IMAGE_TAG} /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv

ARG INSTALL_EMBEDDINGS=false

WORKDIR /app

# Install dependencies strictly from pyproject.toml + uv.lock for reproducible builds.
COPY pyproject.toml uv.lock ./
RUN if [ "$INSTALL_EMBEDDINGS" = "true" ]; then \
      uv sync --frozen --no-dev --group embeddings --no-install-project; \
    else \
      uv sync --frozen --no-dev --no-install-project; \
    fi

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    UPLOAD_DIR="/app/data/uploads" \
    ENVIRONMENT="production"

RUN groupadd --system --gid 10001 appuser && \
    useradd --system --uid 10001 --gid appuser --create-home --home-dir /home/appuser appuser

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY --chown=appuser:appuser alembic.ini ./
COPY --chown=appuser:appuser alembic ./alembic
COPY --chown=appuser:appuser app ./app

RUN mkdir -p /app/data/uploads && chown -R appuser:appuser /app/data

USER appuser

EXPOSE 8000

STOPSIGNAL SIGTERM

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/live', timeout=3).read()"]

# Production ASGI command: single worker by default (see header note).
# Proxy headers are handled by FastAPI via TRUST_PROXY_HEADERS + TRUSTED_PROXY_IPS.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-server-header", "--timeout-graceful-shutdown", "15"]
