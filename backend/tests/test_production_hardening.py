"""Production hardening verification tests (Phase 7)."""

from __future__ import annotations

import pytest
from app.core.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import StaticPool, create_engine


def test_production_settings_fail_fast_on_insecure_values() -> None:
    base = {
        "_env_file": None,
        "environment": "production",
        "debug": False,
        "jwt_secret_key": "a" * 48,
        "postgres_password": "real-strong-password-123",
        "cors_origins": "https://app.example.com",
        "trusted_hosts": "app.example.com,localhost",
    }
    valid = Settings(**base)
    assert valid.api_docs_enabled is False
    assert valid.operational_metrics_enabled is False

    # Rejects DEBUG=true
    with pytest.raises(ValidationError, match="DEBUG"):
        Settings(**{**base, "debug": True})

    # Rejects placeholder secret
    with pytest.raises(ValidationError, match="placeholder"):
        Settings(**{**base, "jwt_secret_key": "replace_with_a_very_long_secret_value_123456"})

    # Rejects wildcard CORS
    with pytest.raises(ValidationError, match="CORS_ORIGINS"):
        Settings(**{**base, "cors_origins": "*"})

    # Rejects wildcard TRUSTED_HOSTS
    with pytest.raises(ValidationError, match="TRUSTED_HOSTS"):
        Settings(**{**base, "trusted_hosts": "*"})

    # Rejects missing postgres password when DATABASE_URL absent
    with pytest.raises(ValidationError, match="POSTGRES_PASSWORD"):
        Settings(**{**base, "postgres_password": ""})


def test_health_live_docs_metrics_gates_and_security_headers() -> None:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment="testing",
        jwt_secret_key="t" * 48,
        database_url="sqlite:///:memory:",
        enable_api_docs=False,
        metrics_enabled=False,
        max_request_body_mb=1,
    )
    app = create_app(settings=settings, engine=engine)
    client = TestClient(app)

    # Lightweight liveness probe works without DB
    live = client.get("/api/v1/health/live")
    assert live.status_code == 200
    assert live.json()["status"] == "ok"
    assert live.headers["X-Content-Type-Options"] == "nosniff"
    assert live.headers["X-Frame-Options"] == "DENY"
    assert "Content-Security-Policy" in live.headers

    # Docs and metrics disabled cleanly when configured off
    assert client.get("/api/v1/docs").status_code == 404
    assert client.get("/api/v1/openapi.json").status_code == 404
    assert client.get("/api/v1/health/metrics").status_code == 404

    # Auth endpoints set no-store cache headers
    auth_resp = client.get("/api/v1/auth/me")
    assert auth_resp.status_code == 401
    assert auth_resp.headers.get("Cache-Control") == "no-store"

    # Global request body size guard rejects oversized non-upload JSON
    big = client.post(
        "/api/v1/auth/login",
        content=b"{}",
        headers={"Content-Type": "application/json", "Content-Length": str(2 * 1024 * 1024)},
    )
    assert big.status_code == 413
