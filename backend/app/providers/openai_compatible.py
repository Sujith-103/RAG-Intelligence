"""Async OpenAI-compatible HTTP LLM provider supporting Groq, Ollama, and OpenAI."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.providers.llm import LLMMessage, LLMProvider, LLMResponse
from app.providers.llm_errors import (
    LLMAuthError,
    LLMConfigurationError,
    LLMContextLengthError,
    LLMProviderError,
    LLMRateLimitError,
    LLMResponseError,
    LLMTimeoutError,
)

logger = logging.getLogger(__name__)

_RETRYABLE_STATUS_CODES = frozenset({429, 502, 503, 504})
_CONTEXT_LIMIT_HINTS = (
    "context length",
    "context_length_exceeded",
    "maximum context",
    "token limit",
    "too many tokens",
    "reduce the length",
)


def _is_context_limit_error(body_text: str) -> bool:
    lowered = body_text.lower()
    return any(hint in lowered for hint in _CONTEXT_LIMIT_HINTS)


def _parse_retry_after(header_value: str | None) -> float | None:
    if not header_value:
        return None
    try:
        parsed = float(header_value.strip())
    except ValueError:
        return None
    return max(0.0, min(parsed, 5.0))


class OpenAICompatibleLLMProvider(LLMProvider):
    """Provider adapter speaking the OpenAI chat-completions REST/SSE protocol.

    Works uniformly with Groq (`https://api.groq.com/openai/v1`), OpenAI or any
    OpenAI-compatible endpoint, and Ollama (`http://localhost:11434/v1`).
    """

    def __init__(
        self,
        *,
        provider_name: str,
        model_name: str,
        base_url: str,
        api_key: str | None = None,
        require_api_key: bool = True,
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
        retry_base_delay: float = 0.25,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._provider_name = provider_name
        self._model_name = model_name
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key.strip() if api_key else None
        self._require_api_key = require_api_key
        self._timeout_seconds = max(1.0, float(timeout_seconds))
        self._max_retries = max(0, int(max_retries))
        self._retry_base_delay = max(0.0, float(retry_base_delay))
        self._transport = transport

    @property
    def provider_name(self) -> str:
        return self._provider_name

    @property
    def model_name(self) -> str:
        return self._model_name

    def _ensure_configured(self) -> None:
        if not self._base_url:
            raise LLMConfigurationError(
                f"Base URL is not configured for LLM provider '{self._provider_name}'."
            )
        if not self._model_name:
            raise LLMConfigurationError(
                f"Model name is not configured for LLM provider '{self._provider_name}'."
            )
        if self._require_api_key and not self._api_key:
            raise LLMConfigurationError(
                f"API key is not configured for LLM provider '{self._provider_name}'."
            )

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        return headers

    def _build_payload(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float,
        max_tokens: int | None,
        stream: bool,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self._model_name,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": temperature,
            "stream": stream,
        }
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens
        return payload

    def _map_http_error(self, status_code: int, body_text: str) -> LLMProviderError:
        if status_code in (401, 403):
            return LLMAuthError(
                f"Authentication failed with LLM provider '{self._provider_name}'."
            )
        if status_code == 429:
            return LLMRateLimitError(
                f"Rate limit exceeded for LLM provider '{self._provider_name}'. Please retry."
            )
        if status_code in (400, 413) and _is_context_limit_error(body_text):
            return LLMContextLengthError(
                "The prompt exceeded the configured model's context length limit."
            )
        if status_code >= 500:
            return LLMProviderError(
                f"LLM provider '{self._provider_name}' is temporarily unavailable "
                f"(HTTP {status_code})."
            )
        return LLMProviderError(
            f"LLM provider '{self._provider_name}' rejected the request (HTTP {status_code})."
        )

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=httpx.Timeout(self._timeout_seconds),
            transport=self._transport,
        )

    async def generate(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        self._ensure_configured()
        url = f"{self._base_url}/chat/completions"
        payload = self._build_payload(
            messages, temperature=temperature, max_tokens=max_tokens, stream=False
        )
        start = time.perf_counter()

        last_error: LLMProviderError | None = None
        async with self._client() as client:
            for attempt in range(self._max_retries + 1):
                try:
                    response = await client.post(url, json=payload, headers=self._headers())
                except httpx.TimeoutException as exc:
                    last_error = LLMTimeoutError(
                        f"Request to LLM provider '{self._provider_name}' timed out."
                    )
                    logger.warning(
                        "LLM timeout provider=%s attempt=%d/%d",
                        self._provider_name,
                        attempt + 1,
                        self._max_retries + 1,
                    )
                    if attempt < self._max_retries:
                        await asyncio.sleep(min(self._retry_base_delay * (2**attempt), 4.0))
                        continue
                    raise last_error from exc
                except httpx.RequestError as exc:
                    last_error = LLMProviderError(
                        f"Network error contacting LLM provider '{self._provider_name}'."
                    )
                    if attempt < self._max_retries:
                        await asyncio.sleep(min(self._retry_base_delay * (2**attempt), 4.0))
                        continue
                    raise last_error from exc

                if response.status_code < 400:
                    return self._parse_completion_response(response, start)

                mapped = self._map_http_error(response.status_code, response.text)
                if response.status_code in _RETRYABLE_STATUS_CODES and attempt < self._max_retries:
                    delay = _parse_retry_after(response.headers.get("Retry-After"))
                    if delay is None:
                        delay = min(self._retry_base_delay * (2**attempt), 4.0)
                    logger.warning(
                        "Retryable LLM error provider=%s status=%d attempt=%d/%d",
                        self._provider_name,
                        response.status_code,
                        attempt + 1,
                        self._max_retries + 1,
                    )
                    await asyncio.sleep(delay)
                    last_error = mapped
                    continue

                raise mapped

        raise last_error or LLMProviderError(
            f"LLM request to '{self._provider_name}' failed after retries."
        )

    def _parse_completion_response(
        self, response: httpx.Response, start_time: float
    ) -> LLMResponse:
        try:
            data = response.json()
            choices = data.get("choices")
            if not isinstance(choices, list) or not choices:
                raise LLMResponseError("LLM provider returned no completion choices.")
            message = choices[0].get("message") or {}
            content = message.get("content")
            if not isinstance(content, str):
                raise LLMResponseError("LLM provider returned non-text content.")
            cleaned = content.strip()
            if not cleaned:
                raise LLMResponseError("LLM provider returned an empty response.")
            usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
            prompt_tokens = (
                int(usage["prompt_tokens"])
                if isinstance(usage.get("prompt_tokens"), int)
                else None
            )
            completion_tokens = (
                int(usage["completion_tokens"])
                if isinstance(usage.get("completion_tokens"), int)
                else None
            )
            model = str(data.get("model") or self._model_name)
        except LLMResponseError:
            raise
        except Exception as exc:
            raise LLMResponseError("LLM provider returned an invalid JSON payload.") from exc

        latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
        return LLMResponse(
            content=cleaned,
            model=model,
            provider=self._provider_name,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=latency_ms,
        )

    async def stream(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> AsyncIterator[str]:
        self._ensure_configured()
        url = f"{self._base_url}/chat/completions"
        payload = self._build_payload(
            messages, temperature=temperature, max_tokens=max_tokens, stream=True
        )

        async with self._client() as client:
            try:
                async with client.stream(
                    "POST", url, json=payload, headers=self._headers()
                ) as response:
                    if response.status_code >= 400:
                        body = (await response.aread()).decode("utf-8", errors="ignore")
                        raise self._map_http_error(response.status_code, body)

                    async for line in response.aiter_lines():
                        stripped = line.strip()
                        if not stripped or not stripped.startswith("data:"):
                            continue
                        raw_data = stripped[5:].strip()
                        if raw_data == "[DONE]":
                            break
                        try:
                            event = json.loads(raw_data)
                        except json.JSONDecodeError as exc:
                            raise LLMResponseError(
                                "LLM stream emitted malformed JSON data."
                            ) from exc
                        choices = event.get("choices") or []
                        if not choices:
                            continue
                        delta = choices[0].get("delta") or {}
                        token = delta.get("content")
                        if isinstance(token, str) and token:
                            yield token
            except httpx.TimeoutException as exc:
                raise LLMTimeoutError(
                    f"Streaming request to LLM provider '{self._provider_name}' timed out."
                ) from exc
            except httpx.RequestError as exc:
                raise LLMProviderError(
                    f"Network error streaming from LLM provider '{self._provider_name}'."
                ) from exc
