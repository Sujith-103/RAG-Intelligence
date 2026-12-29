"""Unit tests for lazy embedding provider, BGE prompt handling, and 384-dim validation."""

from __future__ import annotations

import math

import pytest
from app.core.config import Settings
from app.providers.factory import (
    DeterministicMockEmbeddingProvider,
    build_embedding_provider,
)
from app.providers.sentence_transformers_provider import (
    BGE_QUERY_PREFIX,
    SentenceTransformerEmbeddingProvider,
)
from app.providers.validation import (
    EmbeddingValidationError,
    validate_embedding_vector,
    validate_embedding_vectors,
)


class _FakeModel:
    def __init__(self, dim: int = 384) -> None:
        self.dim = dim
        self.calls: list[list[str]] = []

    def encode(self, texts: list[str], **_kwargs):  # type: ignore[no-untyped-def]
        self.calls.append(list(texts))
        return [[0.01] * self.dim for _ in texts]


def test_provider_is_lazy_loaded() -> None:
    provider = SentenceTransformerEmbeddingProvider(model_name="BAAI/bge-small-en-v1.5")
    assert provider.is_loaded is False
    assert provider.dimensions == 384
    assert provider.embed_documents([]) == []
    assert provider.is_loaded is False


def test_bge_query_prefix_and_384_dim_validation() -> None:
    fake_model = _FakeModel(dim=384)
    provider = SentenceTransformerEmbeddingProvider(
        model_name="BAAI/bge-small-en-v1.5",
        model_instance=fake_model,
    )
    docs = provider.embed_documents(["doc one", "doc two"])
    assert len(docs) == 2
    assert len(docs[0]) == 384
    assert fake_model.calls[0] == ["doc one", "doc two"]

    query_vec = provider.embed_query("what is hybrid search?")
    assert len(query_vec) == 384
    assert fake_model.calls[1] == [f"{BGE_QUERY_PREFIX}what is hybrid search?"]


def test_strict_embedding_dimension_and_finiteness_checks() -> None:
    with pytest.raises(EmbeddingValidationError, match="dimension mismatch"):
        validate_embedding_vector([0.1] * 383, expected_dim=384)
    with pytest.raises(EmbeddingValidationError, match="dimension mismatch"):
        validate_embedding_vector([0.1] * 385, expected_dim=384)
    with pytest.raises(EmbeddingValidationError, match="not finite"):
        validate_embedding_vector([math.nan] + [0.0] * 383, expected_dim=384)
    with pytest.raises(EmbeddingValidationError, match="not finite"):
        validate_embedding_vector([math.inf] + [0.0] * 383, expected_dim=384)
    with pytest.raises(EmbeddingValidationError, match="count mismatch"):
        validate_embedding_vectors([[0.0] * 384], expected_dim=384, expected_count=2)


def test_wrong_model_dimension_fails_on_provider() -> None:
    bad_model = _FakeModel(dim=128)
    provider = SentenceTransformerEmbeddingProvider(model_instance=bad_model)
    with pytest.raises(EmbeddingValidationError, match="expected 384, got 128"):
        provider.embed_documents(["hello"])


def test_deterministic_mock_provider_and_factory_guards() -> None:
    mock = DeterministicMockEmbeddingProvider()
    v1 = mock.embed_query("alpha")
    v2 = mock.embed_query("alpha")
    assert v1 == v2
    assert len(v1) == 384

    prod_mock = Settings(
        environment="production",
        jwt_secret_key="p" * 40,
        database_url="postgresql+psycopg://u:p@localhost:5432/db",
        embedding_provider="mock",
    )
    with pytest.raises(ValueError, match="forbidden in production"):
        build_embedding_provider(prod_mock)

    wrong_dim = Settings(
        environment="testing",
        jwt_secret_key="t" * 40,
        database_url="sqlite:///:memory:",
        embedding_dim=768,
    )
    with pytest.raises(ValueError, match="does not match"):
        build_embedding_provider(wrong_dim)
