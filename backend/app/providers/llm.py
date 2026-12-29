"""Abstract LLM provider contract for Groq, Ollama, and OpenAI adapters (Phase 4+)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Literal

Role = Literal["system", "user", "assistant"]


@dataclass(frozen=True)
class LLMMessage:
    """Provider-agnostic chat message."""

    role: Role
    content: str


@dataclass(frozen=True)
class LLMResponse:
    """Normalized LLM generation result."""

    content: str
    model: str
    provider: str
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    latency_ms: float | None = None
    metadata: dict[str, object] = field(default_factory=dict)


class LLMProvider(ABC):
    """Interface implemented by Groq, Ollama, and OpenAI adapters."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Canonical provider identifier (e.g., 'groq', 'ollama', 'openai')."""

    @property
    @abstractmethod
    def model_name(self) -> str:
        """Configured model name."""

    @abstractmethod
    async def generate(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        """Generate a complete response from chat messages."""

    @abstractmethod
    def stream(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> AsyncIterator[str]:
        """Yield response text chunks incrementally."""
