"""Tests for health and readiness endpoints."""

from __future__ import annotations

from app.core.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient
from sqlalchemy import create_engine


def test_health_ok_with_sqlite_test_db(client: TestClient) -> None:
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"]["status"] == "up"
    assert body["providers"]["embedding_model"] == "BAAI/bge-small-en-v1.5"
    assert body["providers"]["llm_provider"] == "groq"
    assert body["providers"]["llm_configured"] is False

    ready = client.get("/api/v1/health/ready")
    assert ready.status_code == 200


def test_health_degraded_and_readiness_503_when_db_unreachable() -> None:
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment="testing",
        jwt_secret_key="health-test-secret-with-sufficient-length-987654",
        database_url="postgresql+psycopg://invalid:invalid@127.0.0.1:1/nonexistent",
        db_connect_timeout_seconds=1,
    )
    bad_engine = create_engine(
        settings.effective_database_url,
        connect_args={"connect_timeout": 1},
        future=True,
    )
    app = create_app(settings=settings, engine=bad_engine)
    try:
        with TestClient(app) as c:
            health = c.get("/api/v1/health")
            assert health.status_code == 200
            assert health.json()["status"] == "degraded"
            assert health.json()["database"]["status"] == "down"

            ready = c.get("/api/v1/health/ready")
            assert ready.status_code == 503
            assert ready.json()["database"]["status"] == "down"
    finally:
        bad_engine.dispose()
