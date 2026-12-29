"""Typed error hierarchy for provider-independent LLM operations."""

from __future__ import annotations


class LLMProviderError(Exception):
    """Base error for LLM generation and streaming failures."""


class LLMConfigurationError(LLMProviderError):
    """Raised when provider credentials or configuration are missing/invalid."""


class LLMAuthError(LLMProviderError):
    """Raised when the upstream provider rejects authentication credentials."""


class LLMRateLimitError(LLMProviderError):
    """Raised when the upstream provider enforces rate limiting after retries."""


class LLMTimeoutError(LLMProviderError):
    """Raised when an LLM request exceeds the configured timeout."""


class LLMContextLengthError(LLMProviderError):
    """Raised when the prompt exceeds the model's maximum context window."""


class LLMResponseError(LLMProviderError):
    """Raised when the upstream provider returns a malformed or empty response."""
