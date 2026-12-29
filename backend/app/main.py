"""FastAPI application factory and ASGI entrypoint."""

from __future__ import annotations

import logging
import re
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import Engine
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.core.observability import metrics_collector, request_id_var
from app.core.rate_limit import SlidingWindowRateLimiter
from app.db.session import build_engine, build_session_factory
from app.ingestion.storage import LocalFileStorage
from app.providers.embedding import EmbeddingProvider
from app.providers.factory import build_embedding_provider
from app.providers.llm import LLMProvider
from app.providers.llm_factory import build_llm_provider
from app.services.evaluation_runner_service import (
    EvaluationJobExecutor,
    EvaluationRunner,
    ThreadPoolEvaluationRunner,
)
from app.services.ingestion_service import (
    IngestionRunner,
    IngestionService,
    ThreadPoolIngestionRunner,
)

logger = logging.getLogger(__name__)
_SAFE_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_UPLOAD_PATH_RE = re.compile(r"/knowledge-bases/[^/]+/documents/?$")
_MULTIPART_OVERHEAD_BYTES = 1_048_576


def create_app(
    *,
    settings: Settings | None = None,
    engine: Engine | None = None,
    embedding_provider: EmbeddingProvider | None = None,
    llm_provider: LLMProvider | None = None,
    ingestion_runner: IngestionRunner | None = None,
    evaluation_runner: EvaluationRunner | None = None,
) -> FastAPI:
    """Create and configure a FastAPI instance (supports DI for tests)."""
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings.log_level)

    db_engine = engine or build_engine(resolved_settings)
    owns_engine = engine is None
    session_factory = build_session_factory(db_engine)
    file_storage = LocalFileStorage(resolved_settings.upload_dir)
    embedder = embedding_provider or build_embedding_provider(resolved_settings)
    llm = llm_provider or build_llm_provider(resolved_settings)
    ingestion_service = IngestionService(
        session_factory=session_factory,
        storage=file_storage,
        embedding_provider=embedder,
        settings=resolved_settings,
    )
    runner = ingestion_runner or ThreadPoolIngestionRunner(
        ingestion_service,
        max_workers=resolved_settings.ingestion_max_workers,
    )
    owns_runner = ingestion_runner is None
    eval_executor = EvaluationJobExecutor(
        session_factory=session_factory,
        embedding_provider=embedder,
        llm_provider=llm,
        settings=resolved_settings,
    )
    eval_runner = evaluation_runner or ThreadPoolEvaluationRunner(
        eval_executor,
        max_workers=resolved_settings.evaluation_max_workers,
    )
    owns_eval_runner = evaluation_runner is None

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "Starting %s v%s (env=%s, debug=%s, api_docs=%s, metrics=%s, trust_proxy_headers=%s)",
            resolved_settings.app_name,
            resolved_settings.app_version,
            resolved_settings.environment,
            resolved_settings.debug,
            resolved_settings.api_docs_enabled,
            resolved_settings.operational_metrics_enabled,
            resolved_settings.trust_proxy_headers,
        )
        # Best-effort stale recovery; never block startup if PostgreSQL is offline.
        try:
            ingestion_service.recover_stale_documents()
        except Exception as exc:
            logger.debug(
                "Skipped stale document recovery on startup (%s).",
                exc.__class__.__name__,
            )
        try:
            yield
        finally:
            if owns_eval_runner:
                eval_runner.shutdown(wait=True)
            if owns_runner:
                runner.shutdown(wait=True)
            if owns_engine:
                db_engine.dispose()

    docs_enabled = resolved_settings.api_docs_enabled
    app = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.app_version,
        description=(
            "Production-oriented personal knowledge assistant with hybrid retrieval, "
            "citation-grounded generation, permission-aware search, and evaluation."
        ),
        docs_url=f"{resolved_settings.api_v1_prefix}/docs" if docs_enabled else None,
        redoc_url=f"{resolved_settings.api_v1_prefix}/redoc" if docs_enabled else None,
        openapi_url=f"{resolved_settings.api_v1_prefix}/openapi.json" if docs_enabled else None,
        lifespan=lifespan,
    )

    app.state.settings = resolved_settings
    app.state.engine = db_engine
    app.state.session_factory = session_factory
    app.state.file_storage = file_storage
    app.state.embedding_provider = embedder
    app.state.llm_provider = llm
    app.state.ingestion_service = ingestion_service
    app.state.ingestion_runner = runner
    app.state.evaluation_executor = eval_executor
    app.state.evaluation_runner = eval_runner
    max_keys = resolved_settings.rate_limit_max_keys
    app.state.auth_rate_limiter = SlidingWindowRateLimiter(
        max_requests=resolved_settings.auth_rate_limit_max_attempts,
        window_seconds=resolved_settings.auth_rate_limit_window_seconds,
        max_keys=max_keys,
    )
    app.state.upload_rate_limiter = SlidingWindowRateLimiter(
        max_requests=resolved_settings.upload_rate_limit_max_attempts,
        window_seconds=resolved_settings.upload_rate_limit_window_seconds,
        max_keys=max_keys,
    )
    app.state.search_rate_limiter = SlidingWindowRateLimiter(
        max_requests=resolved_settings.search_rate_limit_max_attempts,
        window_seconds=resolved_settings.search_rate_limit_window_seconds,
        max_keys=max_keys,
    )
    app.state.chat_rate_limiter = SlidingWindowRateLimiter(
        max_requests=resolved_settings.chat_rate_limit_max_attempts,
        window_seconds=resolved_settings.chat_rate_limit_window_seconds,
        max_keys=max_keys,
    )
    app.state.memory_rate_limiter = SlidingWindowRateLimiter(
        max_requests=resolved_settings.memory_rate_limit_max_attempts,
        window_seconds=resolved_settings.memory_rate_limit_window_seconds,
        max_keys=max_keys,
    )
    app.state.eval_rate_limiter = SlidingWindowRateLimiter(
        max_requests=resolved_settings.eval_rate_limit_max_attempts,
        window_seconds=resolved_settings.eval_rate_limit_window_seconds,
        max_keys=max_keys,
    )

    if resolved_settings.trusted_host_list and "*" not in resolved_settings.trusted_host_list:
        app.add_middleware(
            TrustedHostMiddleware,
            allowed_hosts=resolved_settings.trusted_host_list,
        )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )

    api_prefix = resolved_settings.api_v1_prefix
    docs_paths = {f"{api_prefix}/docs", f"{api_prefix}/redoc"}
    auth_prefix = f"{api_prefix}/auth"

    @app.middleware("http")
    async def enforce_request_size_limit(request: Request, call_next) -> Response:  # type: ignore[no-untyped-def]
        if request.method in ("POST", "PUT", "PATCH"):
            is_upload = bool(_UPLOAD_PATH_RE.search(request.url.path))
            max_bytes = (
                resolved_settings.max_upload_size_bytes + _MULTIPART_OVERHEAD_BYTES
                if is_upload
                else resolved_settings.max_request_body_bytes
            )
            content_length = request.headers.get("content-length")
            if content_length is not None:
                try:
                    declared_bytes = int(content_length)
                except ValueError:
                    return JSONResponse(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        content={
                            "error": {
                                "code": "invalid_content_length",
                                "message": "Invalid Content-Length header.",
                            }
                        },
                    )
                if declared_bytes > max_bytes:
                    return JSONResponse(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        content={
                            "error": {
                                "code": "payload_too_large",
                                "message": "Request body exceeds the maximum allowed size.",
                            }
                        },
                    )
        return await call_next(request)

    @app.middleware("http")
    async def add_correlation_and_security_headers(request: Request, call_next) -> Response:  # type: ignore[no-untyped-def]
        inbound_id = request.headers.get("X-Request-ID", "").strip()
        req_id = inbound_id if _SAFE_REQUEST_ID_RE.match(inbound_id) else uuid.uuid4().hex
        token = request_id_var.set(req_id)
        start = time.perf_counter()
        try:
            response: Response = await call_next(request)
            elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
            metrics_collector.increment("http_requests_total")
            if response.status_code >= 400:
                metrics_collector.increment(f"http_errors_{response.status_code // 100}xx")
            metrics_collector.record_latency("http_request_ms", elapsed_ms)
            response.headers["X-Request-ID"] = req_id
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("X-Frame-Options", "DENY")
            response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
            response.headers.setdefault(
                "Permissions-Policy", "camera=(), microphone=(), geolocation=()"
            )
            if request.url.path not in docs_paths:
                response.headers.setdefault(
                    "Content-Security-Policy",
                    "default-src 'none'; frame-ancestors 'none'",
                )
            if request.url.path.startswith(auth_prefix):
                response.headers.setdefault("Cache-Control", "no-store")
                response.headers.setdefault("Pragma", "no-cache")
            if resolved_settings.environment == "production":
                response.headers.setdefault(
                    "Strict-Transport-Security",
                    "max-age=31536000; includeSubDomains",
                )
            return response
        finally:
            request_id_var.reset(token)

    register_exception_handlers(app)
    app.include_router(api_router, prefix=resolved_settings.api_v1_prefix)
    return app


app = create_app()
