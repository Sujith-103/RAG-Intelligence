"""Abstract embedding provider contract (independent of LLM generation)."""

from __future__ import annotations

from abc import ABC, abstractmethod


class EmbeddingProvider(ABC):
    """Interface implemented by local sentence-transformers and test mock providers."""

    @property
    @abstractmethod
    def model_name(self) -> str:
        """Canonical embedding model identifier (e.g., 'BAAI/bge-small-en-v1.5')."""

    @property
    @abstractmethod
    def dimensions(self) -> int:
        """Output vector dimensionality matching pgvector column width."""

    @abstractmethod
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of document chunk texts."""

    @abstractmethod
    def embed_query(self, text: str) -> list[float]:
        """Embed a single retrieval query."""
