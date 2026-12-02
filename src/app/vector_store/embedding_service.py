import time
import torch
import logging
from functools import lru_cache

from sentence_transformers import SentenceTransformer

from app.core.config import settings

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def get_embedding_model():
    """Загружает embedding-модель один раз."""

    logger.info(
        "[Embeddings] Загрузка модели: %s",
        settings.EMBEDDING_MODEL
    )

    model = SentenceTransformer(
        settings.EMBEDDING_MODEL,
        device="cpu"
    )

    model.max_seq_length = 512

    logger.info(
        "[Embeddings] Модель загружена. Лимит: %s токенов",
        model.max_seq_length
    )

    return model


def _create_embeddings(
    texts: list[str],
    prefix: str
) -> list[list[float]]:
    """Создаёт embeddings с указанным префиксом."""

    if not texts:
        return []

    model = get_embedding_model()

    prepared_texts = [
        prefix + text
        for text in texts
    ]

    embeddings = model.encode(
        prepared_texts,
        batch_size=settings.EMBEDDING_BATCH_SIZE,
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False
    )

    return embeddings.tolist()


def create_document_embeddings(
    texts: list[str]
) -> list[list[float]]:
    """Создаёт embeddings для фрагментов книг."""

    return _create_embeddings(
        texts,
        prefix="passage: "
    )


def create_query_embedding(
    query: str
) -> list[float]:
    """Создаёт embedding для поискового запроса."""

    if not query.strip():
        raise ValueError("Поисковый запрос не должен быть пустым")

    embeddings = _create_embeddings(
        [query],
        prefix="query: "
    )

    return embeddings[0]


def create_embeddings(
    texts: list[str]
) -> list[list[float]]:
    """Временная совместимость со старым импортом."""

    return create_document_embeddings(texts)
