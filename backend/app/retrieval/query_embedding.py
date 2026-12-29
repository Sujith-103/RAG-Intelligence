"""Dedicated query validation and embedding service reusing EmbeddingProvider."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from app.providers.embedding import EmbeddingProvider
from app.providers.validation import (
    REQUIRED_EMBEDDING_DIM,
    EmbeddingValidationError,
    validate_embedding_vector,
)
from app.retrieval.errors import InvalidQueryError, QueryEmbeddingError

logger = logging.getLogger(__name__)

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


@dataclass(frozen=True)
class EmbeddedQuery:
    """Validated query text paired with its verified embedding vector."""

    query: str
    vector: list[float]
    model_name: str
    dimensions: int


class QueryEmbeddingService:
    """Validates natural-language queries and embeds them via the configured provider.

    Reuses the injected EmbeddingProvider instance (including lazy loading and BGE
    query-prefix formatting) without duplicating model-loading logic.
    """

    def __init__(
        self,
        embedding_provider: EmbeddingProvider,
        *,
        expected_dim: int = REQUIRED_EMBEDDING_DIM,
        max_query_chars: int = 2000,
    ) -> None:
        if expected_dim <= 0:
            raise ValueError("expected_dim must be positive.")
        if max_query_chars <= 0:
            raise ValueError("max_query_chars must be positive.")
        self._provider = embedding_provider
        self._expected_dim = expected_dim
        self._max_query_chars = max_query_chars

    @property
    def expected_dim(self) -> int:
        return self._expected_dim

    def validate_query(self, raw_query: str) -> str:
        """Normalize and bound-check a user search query."""
        if not isinstance(raw_query, str):
            raise InvalidQueryError("Search query must be a string.")
        cleaned = _CONTROL_CHARS_RE.sub("", raw_query).strip()
        cleaned = re.sub(r"\s+", " ", cleaned)
        if not cleaned:
            raise InvalidQueryError("Search query cannot be empty.")
        if len(cleaned) > self._max_query_chars:
            raise InvalidQueryError(
                f"Search query exceeds maximum length of {self._max_query_chars} characters."
            )
        return cleaned

    def embed_query(self, raw_query: str) -> EmbeddedQuery:
        """Validate the query, compute its embedding, and verify dimension/finiteness."""
        cleaned = self.validate_query(raw_query)

        if self._provider.dimensions != self._expected_dim:
            raise QueryEmbeddingError(
                "Configured embedding provider dimensions do not match the retrieval schema."
            )

        try:
            raw_vector = self._provider.embed_query(cleaned)
        except Exception as exc:
            logger.warning("Query embedding generation failed (%s).", exc.__class__.__name__)
            raise QueryEmbeddingError("Failed to generate query embedding.") from exc

        try:
            validated = validate_embedding_vector(raw_vector, expected_dim=self._expected_dim)
        except EmbeddingValidationError as exc:
            logger.warning("Query embedding failed validation: %s", exc)
            raise QueryEmbeddingError("Generated query embedding failed validation.") from exc

        return EmbeddedQuery(
            query=cleaned,
            vector=validated,
            model_name=self._provider.model_name,
            dimensions=self._expected_dim,
        )
