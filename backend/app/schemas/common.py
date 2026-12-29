"""Shared API response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: object | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail


class DatabaseComponentStatus(BaseModel):
    status: Literal["up", "down"]
    pgvector_available: bool
    latency_ms: float | None = None
    error: str | None = None


class ProviderConfigSummary(BaseModel):
    embedding_provider: str
    embedding_model: str
    embedding_dim: int
    llm_provider: str
    llm_model: str
    llm_configured: bool


class LivenessResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str
    environment: str
    timestamp: datetime


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    service: str
    version: str
    environment: str
    timestamp: datetime
    database: DatabaseComponentStatus
    providers: ProviderConfigSummary
