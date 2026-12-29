"""Tests for centralized configuration and security validation."""

from __future__ import annotations

import pytest
from app.core.config import Settings


def test_production_requires_strong_jwt_secret() -> None:
    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        Settings(
            environment="production",
            jwt_secret_key="too-short",
            database_url="postgresql+psycopg://u:p@localhost:5432/db",
        )


def test_production_rejects_sqlite_database_url() -> None:
    with pytest.raises(ValueError, match="PostgreSQL"):
        Settings(
            environment="production",
            jwt_secret_key="a" * 40,
            database_url="sqlite:///./local.db",
        )


def test_development_generates_ephemeral_secret_when_unset() -> None:
    s1 = Settings(environment="development", jwt_secret_key="")
    s2 = Settings(environment="development", jwt_secret_key="")
    assert len(s1.jwt_secret_key) >= 32
    assert s1.jwt_secret_key != s2.jwt_secret_key


def test_effective_database_url_encodes_credentials() -> None:
    settings = Settings(
        environment="testing",
        jwt_secret_key="a" * 40,
        database_url=None,
        postgres_user="rag_user",
        postgres_password="p@ss/word:1",
        postgres_host="db",
        postgres_port=5433,
        postgres_db="rag_db",
    )
    assert settings.effective_database_url == (
        "postgresql+psycopg://rag_user:p%40ss%2Fword%3A1@db:5433/rag_db"
    )


def test_retrieval_default_topk_cannot_exceed_max_topk() -> None:
    with pytest.raises(ValueError, match="RETRIEVAL_DEFAULT_TOP_K"):
        Settings(
            environment="testing",
            jwt_secret_key="a" * 40,
            retrieval_default_top_k=15,
            retrieval_max_top_k=10,
        )
