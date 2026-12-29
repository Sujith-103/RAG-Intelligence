"""Health and readiness endpoints."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from app.core.config import Settings
from app.core.deps import get_app_settings
from app.core.errors import AppError
from app.core.observability import metrics_collector
from app.db.session import check_database_health
from app.schemas.common import (
    DatabaseComponentStatus,
    HealthResponse,
    LivenessResponse,
    ProviderConfigSummary,
)

router = APIRouter(tags=["health"])


def _build_health_response(request: Request, settings: Settings) -> HealthResponse:
    db_health = check_database_health(request.app.state.engine)
    db_status = DatabaseComponentStatus(
        status="up" if db_health.reachable else "down",
        pgvector_available=db_health.pgvector_available,
        latency_ms=db_health.latency_ms,
        error=db_health.error,
    )
    overall = "ok" if db_health.reachable else "degraded"
    return HealthResponse(
        status=overall,
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        timestamp=datetime.now(UTC),
        database=db_status,
        providers=ProviderConfigSummary(
            embedding_provider=settings.embedding_provider,
            embedding_model=settings.embedding_model,
            embedding_dim=settings.embedding_dim,
            llm_provider=settings.llm_provider,
            llm_model=settings.llm_model,
            llm_configured=settings.llm_provider_configured,
        ),
    )


@router.get(
    "/health/live",
    response_model=LivenessResponse,
    summary="Lightweight process liveness probe (no database or provider calls)",
)
def get_liveness(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> LivenessResponse:
    """Return 200 while the application process is responsive."""
    return LivenessResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        timestamp=datetime.now(UTC),
    )


@router.get("/health", response_model=HealthResponse, summary="Service and dependency health")
def get_health(
    request: Request,
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> HealthResponse:
    """Return service status plus live database/pgvector probe results."""
    return _build_health_response(request, settings)


@router.get(
    "/health/ready",
    response_model=HealthResponse,
    summary="Readiness probe (503 when database is unavailable)",
)
def get_readiness(
    request: Request,
    response: Response,
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> HealthResponse:
    """Return 200 when database is reachable, otherwise 503."""
    payload = _build_health_response(request, settings)
    if payload.database.status != "up":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return payload


@router.get(
    "/health/metrics",
    summary="Non-sensitive operational counters and latency summaries",
)
def get_operational_metrics(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> dict[str, object]:
    """Return bounded in-process operational metrics when explicitly enabled."""
    if not settings.operational_metrics_enabled:
        raise AppError(
            "Operational metrics endpoint is disabled.",
            status_code=status.HTTP_404_NOT_FOUND,
            code="metrics_disabled",
        )
    return metrics_collector.snapshot()
