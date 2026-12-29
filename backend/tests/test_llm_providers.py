"""Unit tests for OpenAI-compatible LLM provider (Groq, Ollama, OpenAI) via MockTransport."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest
from app.core.config import Settings
from app.providers.llm import LLMMessage
from app.providers.llm_errors import (
    LLMAuthError,
    LLMConfigurationError,
    LLMContextLengthError,
    LLMRateLimitError,
    LLMResponseError,
    LLMTimeoutError,
)
from app.providers.llm_factory import build_llm_provider
from app.providers.openai_compatible import OpenAICompatibleLLMProvider


def _make_provider(
    handler,
    *,
    api_key: str | None = "gsk_test_secret_key",
    require_api_key: bool = True,
    max_retries: int = 2,
) -> OpenAICompatibleLLMProvider:  # type: ignore[no-untyped-def]
    return OpenAICompatibleLLMProvider(
        provider_name="groq",
        model_name="llama-3.3-70b-versatile",
        base_url="https://api.groq.com/openai/v1",
        api_key=api_key,
        require_api_key=require_api_key,
        max_retries=max_retries,
        retry_base_delay=0.0,
        transport=httpx.MockTransport(handler),
    )


def test_generate_success_parses_content_and_usage() -> None:
    captured_auth: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_auth.append(request.headers.get("Authorization"))
        body = json.loads(request.content.decode("utf-8"))
        assert body["model"] == "llama-3.3-70b-versatile"
        assert body["stream"] is False
        return httpx.Response(
            200,
            json={
                "model": "llama-3.3-70b-versatile",
                "choices": [{"message": {"content": "Hybrid search uses RRF [1]."}}],
                "usage": {"prompt_tokens": 42, "completion_tokens": 11},
            },
        )

    provider = _make_provider(handler)
    resp = asyncio.run(provider.generate([LLMMessage(role="user", content="Explain hybrid.")]))
    assert resp.content == "Hybrid search uses RRF [1]."
    assert resp.provider == "groq"
    assert resp.prompt_tokens == 42
    assert resp.completion_tokens == 11
    assert resp.latency_ms is not None and resp.latency_ms >= 0
    assert captured_auth == ["Bearer gsk_test_secret_key"]


def test_missing_api_key_raises_configuration_error() -> None:
    provider = _make_provider(lambda _req: httpx.Response(200), api_key=None)
    with pytest.raises(LLMConfigurationError, match="API key"):
        asyncio.run(provider.generate([LLMMessage(role="user", content="Hi")]))


def test_auth_failure_not_retried_and_secret_not_leaked() -> None:
    calls = 0

    def handler(_req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(401, json={"error": {"message": "Invalid key gsk_test_secret_key"}})

    provider = _make_provider(handler, max_retries=2)
    with pytest.raises(LLMAuthError) as exc_info:
        asyncio.run(provider.generate([LLMMessage(role="user", content="Hi")]))
    assert calls == 1
    assert "gsk_test_secret_key" not in str(exc_info.value)


def test_rate_limit_retries_then_succeeds_or_fails() -> None:
    attempts = 0

    def flaky_handler(_req: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(429, headers={"Retry-After": "0"}, text="rate limited")
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "Recovered answer [1]."}}]},
        )

    provider = _make_provider(flaky_handler, max_retries=2)
    resp = asyncio.run(provider.generate([LLMMessage(role="user", content="Retry me")]))
    assert resp.content == "Recovered answer [1]."
    assert attempts == 2

    # Exhausted retries raise LLMRateLimitError.
    always_429 = _make_provider(
        lambda _req: httpx.Response(429, headers={"Retry-After": "0"}, text="limit"),
        max_retries=1,
    )
    with pytest.raises(LLMRateLimitError):
        asyncio.run(always_429.generate([LLMMessage(role="user", content="Still limited")]))


def test_context_length_and_timeout_and_empty_response() -> None:
    ctx_calls = 0

    def ctx_handler(_req: httpx.Request) -> httpx.Response:
        nonlocal ctx_calls
        ctx_calls += 1
        return httpx.Response(400, json={"error": {"message": "context_length_exceeded"}})

    with pytest.raises(LLMContextLengthError):
        asyncio.run(
            _make_provider(ctx_handler, max_retries=2).generate(
                [LLMMessage(role="user", content="Huge prompt")]
            )
        )
    assert ctx_calls == 1

    def timeout_handler(_req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    with pytest.raises(LLMTimeoutError):
        asyncio.run(
            _make_provider(timeout_handler, max_retries=1).generate(
                [LLMMessage(role="user", content="Slow")]
            )
        )

    empty_provider = _make_provider(
        lambda _req: httpx.Response(200, json={"choices": [{"message": {"content": "   "}}]})
    )
    with pytest.raises(LLMResponseError, match="empty"):
        asyncio.run(empty_provider.generate([LLMMessage(role="user", content="Hi")]))


def test_sse_streaming_yields_incremental_tokens() -> None:
    sse_body = (
        'data: {"choices":[{"delta":{"content":"Hello "}}]}\n\n'
        'data: {"choices":[{"delta":{"content":"world"}}]}\n\n'
        "data: [DONE]\n\n"
    )

    def stream_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream"},
            content=sse_body.encode("utf-8"),
        )

    async def _collect() -> list[str]:
        provider = _make_provider(stream_handler)
        return [
            tok async for tok in provider.stream([LLMMessage(role="user", content="Stream")])
        ]

    assert asyncio.run(_collect()) == ["Hello ", "world"]


def test_llm_factory_selects_providers_independently_of_embeddings() -> None:
    groq = build_llm_provider(
        Settings(environment="testing", jwt_secret_key="t" * 40, llm_provider="groq")
    )
    assert groq.provider_name == "groq"

    ollama = build_llm_provider(
        Settings(
            environment="testing",
            jwt_secret_key="t" * 40,
            llm_provider="ollama",
            ollama_base_url="http://localhost:11434",
            llm_model="qwen2.5:3b",
        )
    )
    assert ollama.provider_name == "ollama"
    assert ollama.model_name == "qwen2.5:3b"

    openai = build_llm_provider(
        Settings(
            environment="testing",
            jwt_secret_key="t" * 40,
            llm_provider="openai",
            openai_api_key="sk-test",
        )
    )
    assert openai.provider_name == "openai"
