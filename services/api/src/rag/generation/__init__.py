from .base import BaseLLMProvider
from .citations import Citation, GroundedAnswer, CitationValidator
from .mock import MockLLMProvider
from .openai import OpenAILLMProvider
from .gemini import GeminiLLMProvider
from ...config import settings


def get_llm_provider() -> BaseLLMProvider:
    provider = settings.LLM_PROVIDER.lower()
    if provider == "openai" and (settings.LLM_API_KEY or settings.LLM_BASE_URL):
        return OpenAILLMProvider(
            api_key=settings.LLM_API_KEY,
            model_name=settings.LLM_MODEL,
            base_url=settings.LLM_BASE_URL,
            temperature=settings.LLM_TEMPERATURE,
            max_tokens=settings.LLM_MAX_TOKENS,
            timeout_seconds=settings.LLM_TIMEOUT_SECONDS,
            max_retries=settings.LLM_MAX_RETRIES,
        )
    if provider == "gemini" and settings.LLM_API_KEY:
        return GeminiLLMProvider(
            api_key=settings.LLM_API_KEY,
            model_name=settings.LLM_MODEL,
            temperature=settings.LLM_TEMPERATURE,
            max_tokens=settings.LLM_MAX_TOKENS,
            timeout_seconds=settings.LLM_TIMEOUT_SECONDS,
            max_retries=settings.LLM_MAX_RETRIES,
        )
    return MockLLMProvider(model_name=settings.LLM_MODEL)


__all__ = [
    "BaseLLMProvider",
    "Citation",
    "GroundedAnswer",
    "CitationValidator",
    "MockLLMProvider",
    "OpenAILLMProvider",
    "GeminiLLMProvider",
    "get_llm_provider",
]
