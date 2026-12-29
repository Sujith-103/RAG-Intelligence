"""Factory for constructing configured embedding providers safely."""

from __future__ import annotations

import hashlib
import math

from app.core.config import Settings
from app.providers.embedding import EmbeddingProvider
from app.providers.sentence_transformers_provider import SentenceTransformerEmbeddingProvider
from app.providers.validation import (
    REQUIRED_EMBEDDING_DIM,
    validate_embedding_vector,
    validate_embedding_vectors,
)


class DeterministicMockEmbeddingProvider(EmbeddingProvider):
    """Lightweight deterministic mock provider for tests and offline dev only."""

    def __init__(
        self,
        model_name: str = "mock-bge-small",
        dimensions: int = REQUIRED_EMBEDDING_DIM,
    ) -> None:
        self._model_name = model_name
        self._dimensions = dimensions

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def _embed_one(self, text: str) -> list[float]:
        digest = hashlib.sha256(text.encode("utf-8")).digest()
        raw = [((digest[i % len(digest)] / 127.5) - 1.0) for i in range(self._dimensions)]
        norm = math.sqrt(sum(v * v for v in raw)) or 1.0
        return validate_embedding_vector([v / norm for v in raw], expected_dim=self._dimensions)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors = [self._embed_one(text) for text in texts]
        return validate_embedding_vectors(
            vectors,
            expected_dim=self._dimensions,
            expected_count=len(texts),
        )

    def embed_query(self, text: str) -> list[float]:
        return self._embed_one(text)


def build_embedding_provider(settings: Settings) -> EmbeddingProvider:
    """Instantiate the configured embedding provider without eagerly loading model weights."""
    if settings.embedding_dim != REQUIRED_EMBEDDING_DIM:
        raise ValueError(
            f"EMBEDDING_DIM={settings.embedding_dim} does not match the current database schema "
            f"dimension ({REQUIRED_EMBEDDING_DIM}). Update the migration before changing models."
        )

    if settings.embedding_provider == "mock":
        if settings.environment == "production":
            raise ValueError("Mock embedding provider is forbidden in production.")
        return DeterministicMockEmbeddingProvider(
            model_name="mock-bge-small",
            dimensions=settings.embedding_dim,
        )

    return SentenceTransformerEmbeddingProvider(
        model_name=settings.embedding_model,
        dimensions=settings.embedding_dim,
        batch_size=settings.embedding_batch_size,
    )
