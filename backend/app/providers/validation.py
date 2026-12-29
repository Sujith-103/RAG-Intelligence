"""Strict vector dimension and numeric integrity validation for embeddings."""

from __future__ import annotations

import math

REQUIRED_EMBEDDING_DIM = 384


class EmbeddingValidationError(ValueError):
    """Raised when an embedding vector violates dimensionality or finiteness rules."""


def validate_embedding_vector(
    vector: list[float],
    *,
    expected_dim: int = REQUIRED_EMBEDDING_DIM,
) -> list[float]:
    """Validate a single embedding vector has exact dimensionality and finite floats."""
    if len(vector) != expected_dim:
        raise EmbeddingValidationError(
            f"Embedding dimension mismatch: expected {expected_dim}, got {len(vector)}."
        )
    validated: list[float] = []
    for idx, value in enumerate(vector):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise EmbeddingValidationError(
                f"Embedding value at index {idx} must be a real number."
            )
        as_float = float(value)
        if not math.isfinite(as_float):
            raise EmbeddingValidationError(
                f"Embedding value at index {idx} is not finite (NaN or Infinity)."
            )
        validated.append(as_float)
    return validated


def validate_embedding_vectors(
    vectors: list[list[float]],
    *,
    expected_dim: int = REQUIRED_EMBEDDING_DIM,
    expected_count: int | None = None,
) -> list[list[float]]:
    """Validate a batch of embedding vectors against count, dimension, and finiteness."""
    if expected_count is not None and len(vectors) != expected_count:
        raise EmbeddingValidationError(
            f"Embedding count mismatch: expected {expected_count}, got {len(vectors)}."
        )
    return [validate_embedding_vector(vec, expected_dim=expected_dim) for vec in vectors]
