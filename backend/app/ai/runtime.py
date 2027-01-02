from functools import lru_cache

from app.ai.llm import FakeLLM, GeminiClient, GeminiSettings, LLMClient, UnconfiguredLLM
from app.core.config import get_settings


@lru_cache
def get_llm() -> LLMClient:
    settings = get_settings()
    if settings.llm_provider == "fake":
        return FakeLLM()
    if settings.gemini_api_key is None or not settings.gemini_api_key.get_secret_value():
        return UnconfiguredLLM()
    return GeminiClient.from_settings(
        GeminiSettings(
            api_key=settings.gemini_api_key.get_secret_value(),
            model=settings.gemini_model,
            timeout_seconds=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
        )
    )
