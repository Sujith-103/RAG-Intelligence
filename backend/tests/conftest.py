"""Test fixtures using an isolated in-memory SQLite database and temp upload dir."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import app.models  # noqa: F401
import pytest
from app.core.config import Settings
from app.core.security import token_revocation_store
from app.db.base import Base
from app.main import create_app
from app.providers.factory import DeterministicMockEmbeddingProvider
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.pool import StaticPool


@pytest.fixture
def test_settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment="testing",
        jwt_secret_key="test-secret-key-with-sufficient-length-1234567890",
        database_url="sqlite:///:memory:",
        access_token_expire_minutes=30,
        refresh_token_expire_days=7,
        auth_rate_limit_max_attempts=20,
        auth_rate_limit_window_seconds=60,
        upload_rate_limit_max_attempts=50,
        upload_rate_limit_window_seconds=60,
        upload_dir=str(tmp_path / "uploads"),
        embedding_provider="mock",
        cors_origins="http://localhost:5173",
    )


@pytest.fixture
def sqlite_engine() -> Iterator[Engine]:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _enable_sqlite_fks(dbapi_connection, _connection_record) -> None:  # type: ignore[no-untyped-def]
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    try:
        yield engine
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture
def client(test_settings: Settings, sqlite_engine: Engine) -> Iterator[TestClient]:
    token_revocation_store.clear()
    app = create_app(
        settings=test_settings,
        engine=sqlite_engine,
        embedding_provider=DeterministicMockEmbeddingProvider(),
    )
    with TestClient(app) as test_client:
        yield test_client
    token_revocation_store.clear()
