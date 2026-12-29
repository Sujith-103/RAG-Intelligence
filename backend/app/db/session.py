"""SQLAlchemy engine creation, session factory, and health probes."""

from __future__ import annotations

import logging
import time
from collections.abc import Generator
from dataclasses import dataclass

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DatabaseHealth:
    """Structured database connectivity and pgvector extension status."""

    reachable: bool
    pgvector_available: bool
    latency_ms: float | None = None
    error: str | None = None


def build_engine(settings: Settings) -> Engine:
    """Create a SQLAlchemy engine with conservative, configurable connection pooling."""
    url = settings.effective_database_url
    connect_args: dict[str, object] = {}
    engine_kwargs: dict[str, object] = {
        "pool_pre_ping": True,
        "future": True,
    }
    if url.startswith("postgresql"):
        connect_args["connect_timeout"] = settings.db_connect_timeout_seconds
        engine_kwargs["pool_size"] = settings.db_pool_size
        engine_kwargs["max_overflow"] = settings.db_max_overflow
    return create_engine(
        url,
        connect_args=connect_args,
        **engine_kwargs,
    )


def build_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a configured SQLAlchemy session factory."""
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def check_database_health(engine: Engine) -> DatabaseHealth:
    """Probe database connectivity and pgvector extension without crashing."""
    start = time.perf_counter()
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            pgvector_available = False
            if engine.dialect.name == "postgresql":
                row = conn.execute(
                    text("SELECT EXISTS(SELECT 1 FROM pg_extension WHERE extname = 'vector')")
                ).scalar()
                pgvector_available = bool(row)
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return DatabaseHealth(
            reachable=True,
            pgvector_available=pgvector_available,
            latency_ms=latency_ms,
        )
    except Exception as exc:
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        logger.warning("Database health check failed: %s", exc.__class__.__name__)
        return DatabaseHealth(
            reachable=False,
            pgvector_available=False,
            latency_ms=latency_ms,
            error="Database is currently unreachable.",
        )


def session_generator(factory: sessionmaker[Session]) -> Generator[Session, None, None]:
    """Yield a transactional database session and ensure clean closure."""
    session = factory()
    try:
        yield session
    finally:
        session.close()
