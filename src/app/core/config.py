from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    APP_NAME: str = "AI Study Assistant"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = True

    API_V1_PREFIX: str = "/api/v1"

    LLM_PROVIDER: str = "deepseek"

    LLM_API_KEY: str = "sk-crZRFYImJzHIbFPilinUkdEZGQjV4aB7"
    LLM_MODEL: str = "deepseek/deepseek-v4.1-flash"
    LLM_BASE_URL: str = "https://api.proxyapi.ru/v1"

    LLM_TIMEOUT_SECONDS: int = 120
    LLM_MAX_OUTPUT_TOKENS: int = 2000

    # Максимальный размер одной порции исходного текста в символах.
    LLM_SUMMARY_BATCH_CHARS: int = 18000

    DATABASE_URL: str = (
        f"sqlite:///{(ROOT_DIR / 'data' / 'database' / 'app.db').as_posix()}"
    )

    BOOKS_DIR: Path = ROOT_DIR / "data" / "books"
    DATABASE_DIR: Path = ROOT_DIR / "data" / "database"

    CHROMA_DIR: Path = ROOT_DIR / "data" / "chroma"
    EMBEDDING_MODEL: str = "intfloat/multilingual-e5-small"

    CHROMA_COLLECTION_NAME: str = "book_chunks_e5_small"
    # EMBEDDING_BATCH_SIZE: int = 16

    MAX_UPLOAD_SIZE_MB: int = 200
    RAG_MAX_DISTANCE: float = 0.125
    RAG_CANDIDATE_MULTIPLIER: int = 3

    CHUNK_SIZE_CHARS: int = 1200
    CHUNK_OVERLAP_CHARS: int = 150

    CHUNK_SIZE_TOKENS: int = 440
    CHUNK_OVERLAP_TOKENS: int = 40

    EMBEDDING_BATCH_SIZE: int = 64
    CHROMA_BATCH_SIZE: int = 128


    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


@lru_cache
def get_settings():
    return Settings()


settings = get_settings()
#sk-crZRFYImJzHIbFPilinUkdEZGQjV4aB7