import logging

from openai import OpenAI

from app.core.config import settings
from app.llm.base import (
    BaseLLMProvider,
    LLMProviderError
)


logger = logging.getLogger(__name__)


class DeepSeekProvider(BaseLLMProvider):

    def __init__(self):

        api_key = settings.LLM_API_KEY.strip()

        if not api_key:
            raise LLMProviderError(
                "Не указан LLM_API_KEY в файле .env"
            )

        base_url = (
            settings.LLM_BASE_URL.strip()
            or "https://api.deepseek.com"
        )

        self.client = OpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=settings.LLM_TIMEOUT_SECONDS,
            max_retries=2
        )

        self._model_name = settings.LLM_MODEL

    @property
    def model_name(self) -> str:
        return self._model_name

    def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int | None = None
    ) -> str:

        try:

            response = self.client.chat.completions.create(
                model=self.model_name,

                messages=[
                    {
                        "role": "system",
                        "content": system_prompt
                    },
                    {
                        "role": "user",
                        "content": user_prompt
                    }
                ],

                max_tokens=(
                    max_tokens
                    or settings.LLM_MAX_OUTPUT_TOKENS
                ),

                # Для задачи саммари используем обычный
                # режим генерации без отдельного thinking-этапа.
                extra_body={
                    "thinking": {
                        "type": "disabled"
                    }
                }
            )

            content = response.choices[0].message.content

            if not content or not content.strip():
                raise LLMProviderError(
                    "DeepSeek вернул пустой ответ"
                )

            return content.strip()

        except LLMProviderError:
            raise

        except Exception as error:

            logger.exception(
                "Ошибка при обращении к DeepSeek API"
            )

            raise LLMProviderError(
                "Не удалось получить ответ от DeepSeek API"
            ) from error