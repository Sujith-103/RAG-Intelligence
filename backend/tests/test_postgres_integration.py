"""Integration tests requiring a live PostgreSQL 16 + pgvector database.

Skipped automatically unless RUN_INTEGRATION_TESTS=1 is set in the environment.
"""

from __future__ import annotations

import os

import pytest
from app.core.config import Settings
from app.db.session import build_engine, check_database_health
from sqlalchemy import text

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("RUN_INTEGRATION_TESTS") != "1",
        reason="Requires live PostgreSQL + pgvector (set RUN_INTEGRATION_TESTS=1).",
    ),
]


def test_postgres_pgvector_extension_enabled() -> None:
    settings = Settings()
    engine = build_engine(settings)
    try:
        health = check_database_health(engine)
        assert health.reachable is True
        assert health.pgvector_available is True
        with engine.connect() as conn:
            result = conn.execute(
                text("SELECT extname FROM pg_extension WHERE extname = 'vector'")
            ).scalar()
            assert result == "vector"
    finally:
        engine.dispose()
