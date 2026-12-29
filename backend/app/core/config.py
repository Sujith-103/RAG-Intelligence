"""Centralized application configuration using pydantic-settings."""

from __future__ import annotations

import logging
import secrets
from functools import lru_cache
from typing import Literal
from urllib.parse import quote_plus

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

MIN_JWT_SECRET_LENGTH = 32
_PLACEHOLDER_SECRET_MARKERS = (
    "change-me",
    "changeme",
    "replace_with",
    "your-secret",
    "dev-secret",
    "placeholder",
    "example-secret",
)


class Settings(BaseSettings):
    """Typed, environment-driven configuration for RAG Intelligence."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "RAG Intelligence"
    app_version: str = "0.1.0"
    environment: Literal["development", "testing", "production"] = "development"
    debug: bool = False
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    api_v1_prefix: str = "/api/v1"
    enable_api_docs: bool | None = None
    metrics_enabled: bool | None = None

    # CORS, Hosts & Request Safety
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    trusted_hosts: str = "localhost,127.0.0.1,testserver"
    trust_proxy_headers: bool = False
    trusted_proxy_ips: str = ""
    max_request_body_mb: int = Field(default=2, ge=1, le=50)

    # Database
    postgres_host: str = "localhost"
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    postgres_db: str = "rag_intelligence"
    postgres_user: str = "rag_user"
    postgres_password: str = ""
    database_url: str | None = None
    db_connect_timeout_seconds: int = Field(default=3, ge=1, le=30)
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=10, ge=0, le=100)

    # Authentication
    jwt_secret_key: str = ""
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    access_token_expire_minutes: int = Field(default=30, ge=5, le=1440)
    refresh_token_expire_days: int = Field(default=7, ge=1, le=90)

    # Rate Limiting
    auth_rate_limit_max_attempts: int = Field(default=20, ge=1, le=1000)
    auth_rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)
    upload_rate_limit_max_attempts: int = Field(default=30, ge=1, le=1000)
    upload_rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)
    search_rate_limit_max_attempts: int = Field(default=60, ge=1, le=1000)
    search_rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)
    chat_rate_limit_max_attempts: int = Field(default=30, ge=1, le=1000)
    chat_rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)
    memory_rate_limit_max_attempts: int = Field(default=10, ge=1, le=1000)
    memory_rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)
    eval_rate_limit_max_attempts: int = Field(default=20, ge=1, le=1000)
    eval_rate_limit_window_seconds: int = Field(default=60, ge=1, le=3600)
    rate_limit_max_keys: int = Field(default=10000, ge=100, le=200000)
    ingestion_max_workers: int = Field(default=2, ge=1, le=16)
    evaluation_max_workers: int = Field(default=2, ge=1, le=8)

    # Independent Embedding Config (used in Phase 2+)
    embedding_provider: Literal["sentence_transformers", "mock"] = "sentence_transformers"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = Field(default=384, ge=1, le=4096)
    embedding_batch_size: int = Field(default=32, ge=1, le=512)

    # Document Upload & Ingestion Config (Phase 2+)
    upload_dir: str = "data/uploads"
    max_upload_size_mb: int = Field(default=20, ge=1, le=500)
    max_docx_entries: int = Field(default=2000, ge=10, le=50000)
    max_docx_uncompressed_mb: int = Field(default=100, ge=1, le=1000)
    max_docx_compression_ratio: int = Field(default=100, ge=5, le=1000)
    chunk_size_chars: int = Field(default=1200, ge=100, le=10000)
    chunk_overlap_chars: int = Field(default=200, ge=0, le=5000)
    stale_processing_timeout_minutes: int = Field(default=15, ge=1, le=1440)

    # Retrieval Engine Config (Phase 3+)
    retrieval_default_strategy: Literal["dense", "keyword", "hybrid"] = "hybrid"
    retrieval_default_top_k: int = Field(default=5, ge=1, le=50)
    retrieval_max_top_k: int = Field(default=20, ge=1, le=100)
    retrieval_dense_candidate_k: int = Field(default=20, ge=1, le=200)
    retrieval_keyword_candidate_k: int = Field(default=20, ge=1, le=200)
    retrieval_rrf_k: int = Field(default=60, ge=1, le=1000)
    retrieval_similarity_threshold: float = Field(default=0.45, ge=-1.0, le=1.0)
    retrieval_max_query_chars: int = Field(default=2000, ge=10, le=10000)
    retrieval_timeout_ms: int = Field(default=5000, ge=100, le=60000)

    # Advanced Retrieval, Reranking & Diversity Config (Phase 5.1)
    reranker_enabled: bool = False
    reranker_provider: Literal["none", "lexical", "cross_encoder"] = "none"
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    reranker_candidate_k: int = Field(default=15, ge=1, le=100)
    reranker_timeout_seconds: float = Field(default=5.0, ge=0.1, le=60.0)
    reranker_min_score: float | None = None
    mmr_lambda: float = Field(default=0.7, ge=0.0, le=1.0)

    # Independent LLM Generation Config (Phase 4+; optional until generation is invoked)
    llm_provider: Literal["groq", "ollama", "openai"] = "groq"
    llm_model: str = "llama-3.3-70b-versatile"
    groq_api_key: str | None = None
    groq_base_url: str = "https://api.groq.com/openai/v1"
    ollama_base_url: str = "http://localhost:11434"
    openai_api_key: str | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    llm_temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    llm_max_output_tokens: int = Field(default=1024, ge=64, le=8192)
    llm_timeout_seconds: float = Field(default=30.0, ge=1.0, le=180.0)
    llm_max_retries: int = Field(default=2, ge=0, le=5)

    # RAG Grounding & Context Budgets (Phase 4+)
    rag_max_context_chars: int = Field(default=12000, ge=500, le=100000)
    rag_max_chunks_in_context: int = Field(default=6, ge=1, le=20)
    rag_max_excerpt_chars: int = Field(default=320, ge=50, le=1000)
    chat_history_max_messages: int = Field(default=10, ge=0, le=50)
    chat_history_max_chars: int = Field(default=6000, ge=0, le=50000)

    # Conversation Memory & Summarization Config (Phase 5.3)
    memory_summarization_enabled: bool = True
    memory_summary_trigger_messages: int = Field(default=12, ge=4, le=100)
    memory_summary_max_chars: int = Field(default=2000, ge=200, le=10000)

    @field_validator("api_v1_prefix")
    @classmethod
    def _validate_api_prefix(cls, value: str) -> str:
        cleaned = value.strip().rstrip("/")
        if not cleaned.startswith("/"):
            cleaned = f"/{cleaned}"
        return cleaned

    @model_validator(mode="after")
    def _validate_security_and_defaults(self) -> Settings:
        if self.environment == "production":
            if self.debug:
                raise ValueError("DEBUG must be false in production.")
            if len(self.jwt_secret_key) < MIN_JWT_SECRET_LENGTH:
                raise ValueError(
                    f"JWT_SECRET_KEY must be at least {MIN_JWT_SECRET_LENGTH} characters "
                    "in production."
                )
            lowered_secret = self.jwt_secret_key.lower()
            if any(marker in lowered_secret for marker in _PLACEHOLDER_SECRET_MARKERS):
                raise ValueError("JWT_SECRET_KEY must not use a placeholder value in production.")
            if not self.effective_database_url or "sqlite" in self.effective_database_url:
                raise ValueError("A PostgreSQL DATABASE_URL is required in production.")
            if not self.database_url and not self.postgres_password:
                raise ValueError(
                    "POSTGRES_PASSWORD or DATABASE_URL must be configured in production."
                )
            if "*" in self.cors_origin_list:
                raise ValueError("Wildcard CORS_ORIGINS ('*') is not allowed in production.")
            if not self.trusted_host_list or "*" in self.trusted_host_list:
                raise ValueError(
                    "TRUSTED_HOSTS must specify explicit non-wildcard hosts in production."
                )
        elif not self.jwt_secret_key:
            # Generate an ephemeral CSPRNG secret so dev/test never rely on a hardcoded literal.
            self.jwt_secret_key = secrets.token_urlsafe(48)
            if self.environment == "development":
                logger.warning(
                    "JWT_SECRET_KEY is not set; generated an ephemeral secret for this process. "
                    "Tokens will reset on restart. Set JWT_SECRET_KEY in .env for persistence."
                )
        elif len(self.jwt_secret_key) < MIN_JWT_SECRET_LENGTH:
            raise ValueError(
                f"JWT_SECRET_KEY must be at least {MIN_JWT_SECRET_LENGTH} characters when provided."
            )
        if self.chunk_overlap_chars >= self.chunk_size_chars:
            raise ValueError("CHUNK_OVERLAP_CHARS must be strictly less than CHUNK_SIZE_CHARS.")
        if self.retrieval_default_top_k > self.retrieval_max_top_k:
            raise ValueError(
                "RETRIEVAL_DEFAULT_TOP_K must be less than or equal to RETRIEVAL_MAX_TOP_K."
            )
        return self

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def max_docx_uncompressed_bytes(self) -> int:
        return self.max_docx_uncompressed_mb * 1024 * 1024

    @property
    def max_request_body_bytes(self) -> int:
        return self.max_request_body_mb * 1024 * 1024

    @property
    def api_docs_enabled(self) -> bool:
        if self.enable_api_docs is not None:
            return self.enable_api_docs
        return self.environment != "production"

    @property
    def operational_metrics_enabled(self) -> bool:
        if self.metrics_enabled is not None:
            return self.metrics_enabled
        return self.environment != "production"

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def trusted_host_list(self) -> list[str]:
        return [host.strip() for host in self.trusted_hosts.split(",") if host.strip()]

    @property
    def trusted_proxy_ip_set(self) -> frozenset[str]:
        return frozenset(ip.strip() for ip in self.trusted_proxy_ips.split(",") if ip.strip())

    @property
    def effective_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        user = quote_plus(self.postgres_user)
        password = quote_plus(self.postgres_password)
        auth = f"{user}:{password}" if password else user
        return (
            f"postgresql+psycopg://{auth}@{self.postgres_host}:{self.postgres_port}/"
            f"{self.postgres_db}"
        )

    @property
    def llm_provider_configured(self) -> bool:
        if self.llm_provider == "groq":
            return bool(self.groq_api_key)
        if self.llm_provider == "openai":
            return bool(self.openai_api_key)
        if self.llm_provider == "ollama":
            return bool(self.ollama_base_url)
        return False


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
