"""Минимальный HTTP-клиент DeepSeek для RAG-чата.

Клиент изолирован от model_router: это позволяет подключить чат, не меняя
уже работающую генерацию саммари. Использует только стандартную библиотеку.
"""

import json
import logging
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.core.config import settings

logger = logging.getLogger(__name__)


class LLMProviderError(RuntimeError):
    """Ошибка при обращении к внешнему LLM-провайдеру."""


def _read_dotenv_value(names: tuple[str, ...]) -> str | None:
    """Читает значение из переменных окружения или корневого .env."""
    for name in names:
        value = os.getenv(name)
        if value:
            return value.strip().strip("\"'")

    # src/app/llm/chat_client.py -> корень проекта
    env_path = Path(__file__).resolve().parents[3] / ".env"
    if not env_path.is_file():
        return None

    wanted = set(names)
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue

            key, value = line.split("=", 1)
            if key.strip() not in wanted:
                continue

            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            return value or None
    except OSError:
        logger.exception("Не удалось прочитать .env")

    return None


def _get_setting_value(names: tuple[str, ...], default: str | None = None) -> str | None:
    for name in names:
        value = getattr(settings, name, None)
        if value:
            return str(value).strip()
    return _read_dotenv_value(names) or default


def generate_chat_completion(messages: list[dict[str, str]]) -> str:
    """Отправляет сообщения в DeepSeek и возвращает текст ответа."""
    api_key = _get_setting_value(("DEEPSEEK_API_KEY", "LLM_API_KEY"))
    if not api_key:
        raise LLMProviderError(
            "Не задан DEEPSEEK_API_KEY. Добавь ключ в .env и перезапусти FastAPI."
        )

    base_url = _get_setting_value(
        ("DEEPSEEK_BASE_URL", "LLM_BASE_URL"),
        "https://api.deepseek.com"
    )
    model = _get_setting_value(
        ("DEEPSEEK_MODEL", "LLM_MODEL"),
        "deepseek-flash"
    )

    base_url = (base_url or "https://api.deepseek.com").rstrip("/")
    if base_url.endswith("/chat/completions"):
        endpoint = base_url
    else:
        endpoint = f"{base_url}/chat/completions"

    payload = {
        "model": model,
        "messages": messages,
        "stream": False,
        "max_tokens": 2048,
        "thinking": {"type": "disabled"},
    }

    request = Request(
        endpoint,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=90) as response:
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        try:
            error_body = error.read().decode("utf-8", errors="replace")
            parsed = json.loads(error_body)
            message = parsed.get("error", {}).get("message") or error.reason
        except (ValueError, AttributeError):
            message = error.reason

        logger.error(
            "DeepSeek API вернул HTTP %s: %s",
            error.code,
            message
        )
        raise LLMProviderError(
            f"DeepSeek API вернул HTTP {error.code}: {message}"
        ) from error
    except (URLError, TimeoutError, OSError) as error:
        logger.exception("Не удалось подключиться к DeepSeek API")
        raise LLMProviderError(
            "Не удалось подключиться к DeepSeek API. Проверь интернет, VPN и адрес API."
        ) from error
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        logger.exception("DeepSeek вернул некорректный JSON")
        raise LLMProviderError(
            "DeepSeek вернул ответ в неподдерживаемом формате"
        ) from error

    try:
        content = result["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as error:
        logger.error("В ответе DeepSeek отсутствует текст completion")
        raise LLMProviderError(
            "В ответе DeepSeek отсутствует текст ответа"
        ) from error

    if not isinstance(content, str) or not content.strip():
        raise LLMProviderError("DeepSeek вернул пустой ответ")

    return content.strip()
