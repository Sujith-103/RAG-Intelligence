"""Domain errors raised by the retrieval engine."""

from __future__ import annotations


class RetrievalError(Exception):
    """Base error for retrieval failures."""


class InvalidQueryError(RetrievalError):
    """Raised when a user query or retrieval parameter is invalid."""


class QueryEmbeddingError(RetrievalError):
    """Raised when generating or validating a query embedding fails."""


class RetrievalTimeoutError(RetrievalError):
    """Raised when a database retrieval query exceeds the configured timeout."""
