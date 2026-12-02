from functools import lru_cache

from app.core.config import settings
from app.llm.base import BaseLLMProvider
from app.llm.providers.deepseek import DeepSeekProvider


@lru_cache(maxsize=1)
def get_llm_provider() -> BaseLLMProvider:

    provider_name = settings.LLM_PROVIDER.strip().lower()

    if provider_name == "deepseek":
        return DeepSeekProvider()

    raise ValueError(
        f"Неизвестный LLM-провайдер: {provider_name}"
    )