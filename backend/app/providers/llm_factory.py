"""Provider factory selecting Groq, Ollama, or OpenAI independently of embeddings."""

from __future__ import annotations

from app.core.config import Settings
from app.providers.llm import LLMProvider
from app.providers.llm_errors import LLMConfigurationError
from app.providers.openai_compatible import OpenAICompatibleLLMProvider


def build_llm_provider(settings: Settings) -> LLMProvider:
    """Build the configured LLM adapter without performing network I/O or failing startup."""
    if settings.llm_provider == "groq":
        return OpenAICompatibleLLMProvider(
            provider_name="groq",
            model_name=settings.llm_model,
            base_url=settings.groq_base_url,
            api_key=settings.groq_api_key,
            require_api_key=True,
            timeout_seconds=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
        )

    if settings.llm_provider == "openai":
        return OpenAICompatibleLLMProvider(
            provider_name="openai",
            model_name=settings.llm_model,
            base_url=settings.openai_base_url,
            api_key=settings.openai_api_key,
            require_api_key=True,
            timeout_seconds=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
        )

    if settings.llm_provider == "ollama":
        base = settings.ollama_base_url.rstrip("/")
        openai_url = base if base.endswith("/v1") else f"{base}/v1"
        return OpenAICompatibleLLMProvider(
            provider_name="ollama",
            model_name=settings.llm_model,
            base_url=openai_url,
            api_key=None,
            require_api_key=False,
            timeout_seconds=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
        )

    raise LLMConfigurationError(f"Unsupported LLM provider: '{settings.llm_provider}'.")
