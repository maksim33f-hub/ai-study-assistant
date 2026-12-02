from abc import ABC, abstractmethod


class LLMProviderError(RuntimeError):
    """Ошибка при обращении к LLM-провайдеру."""


class BaseLLMProvider(ABC):

    @property
    @abstractmethod
    def model_name(self) -> str:
        pass

    @abstractmethod
    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int
    ) -> str:
        pass