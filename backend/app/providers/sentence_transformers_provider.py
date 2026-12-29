"""Lazy-loaded local sentence-transformers embedding provider (default: BAAI/bge-small-en-v1.5)."""

from __future__ import annotations

import threading
from typing import Any

from app.providers.embedding import EmbeddingProvider
from app.providers.validation import (
    REQUIRED_EMBEDDING_DIM,
    validate_embedding_vector,
    validate_embedding_vectors,
)

# Official BGE v1.5 retrieval prompt recommended for query embeddings only.
BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


class SentenceTransformerEmbeddingProvider(EmbeddingProvider):
    """Local embedding provider backed by sentence-transformers with lazy model loading."""

    def __init__(
        self,
        model_name: str = "BAAI/bge-small-en-v1.5",
        *,
        dimensions: int = REQUIRED_EMBEDDING_DIM,
        batch_size: int = 32,
        normalize_embeddings: bool = True,
        model_instance: Any = None,
    ) -> None:
        if dimensions <= 0:
            raise ValueError("Embedding dimensions must be positive.")
        self._model_name = model_name
        self._dimensions = dimensions
        self._batch_size = max(1, batch_size)
        self._normalize = normalize_embeddings
        self._model: Any = model_instance
        self._load_lock = threading.Lock()

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimensions(self) -> int:
        return self._dimensions

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def _load_model(self) -> Any:
        if self._model is not None:
            return self._model
        with self._load_lock:
            if self._model is not None:
                return self._model
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as exc:
                raise RuntimeError(
                    "Optional dependency 'sentence-transformers' is not installed. "
                    "Install it with: uv sync --group embeddings"
                ) from exc
            self._model = SentenceTransformer(self._model_name)
            return self._model

    def _to_float_lists(self, raw_output: Any) -> list[list[float]]:
        if hasattr(raw_output, "tolist"):
            raw_output = raw_output.tolist()
        return [[float(x) for x in row] for row in raw_output]

    def _format_query(self, text: str) -> str:
        if "bge-" in self._model_name.lower() and not text.startswith(BGE_QUERY_PREFIX):
            return f"{BGE_QUERY_PREFIX}{text}"
        return text

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._load_model()
        encoded = model.encode(
            texts,
            batch_size=self._batch_size,
            normalize_embeddings=self._normalize,
            show_progress_bar=False,
        )
        vectors = self._to_float_lists(encoded)
        return validate_embedding_vectors(
            vectors,
            expected_dim=self._dimensions,
            expected_count=len(texts),
        )

    def embed_query(self, text: str) -> list[float]:
        model = self._load_model()
        formatted = self._format_query(text)
        encoded = model.encode(
            [formatted],
            batch_size=1,
            normalize_embeddings=self._normalize,
            show_progress_bar=False,
        )
        vectors = self._to_float_lists(encoded)
        if len(vectors) != 1:
            raise ValueError(f"Expected 1 query embedding vector, got {len(vectors)}.")
        return validate_embedding_vector(vectors[0], expected_dim=self._dimensions)
