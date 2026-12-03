import time
import logging

from app.core.config import settings
from app.vector_store.chroma_client import get_chroma_client
from app.vector_store.embedding_service import create_document_embeddings


logger = logging.getLogger(__name__)


def get_chunks_collection():
    """Возвращает коллекцию для хранения чанков книг."""

    client = get_chroma_client()

    return client.get_or_create_collection(
        name=settings.CHROMA_COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"}
    )


def save_chunks_to_chroma(
    book_id: str,
    chunk_ids: list[str],
    texts: list[str],
    chapter_ids: list[str | None],
    page_numbers: list[int],
    positions: list[int] | None = None
) -> int:
    """Создаёт embeddings и сохраняет чанки и их метаданные в ChromaDB."""

    if not texts:
        return 0

    if positions is None:
        positions = list(range(len(texts)))

    if not (
        len(chunk_ids)
        == len(texts)
        == len(chapter_ids)
        == len(page_numbers)
        == len(positions)
    ):
        raise ValueError("Количество текстов и метаданных не совпадает")

    if len(set(chunk_ids)) != len(chunk_ids):
        raise ValueError("Идентификаторы чанков должны быть уникальными")

    batch_size = settings.CHROMA_BATCH_SIZE

    if batch_size <= 0:
        raise ValueError("CHROMA_BATCH_SIZE должен быть больше нуля")

    collection = get_chunks_collection()

    try:
        total_batches = (len(texts) + batch_size - 1) // batch_size

        for start in range(0, len(texts), batch_size):
            end = start + batch_size

            batch_texts = texts[start:end]
            batch_ids = chunk_ids[start:end]
            batch_chapter_ids = chapter_ids[start:end]
            batch_pages = page_numbers[start:end]
            batch_positions = positions[start:end]

            metadatas = []

            for chapter_id, page_number, position in zip(
                batch_chapter_ids,
                batch_pages,
                batch_positions
            ):
                metadata = {
                    "book_id": str(book_id),
                    "page_number": int(page_number),
                    "position": int(position)
                }

                if chapter_id is not None:
                    metadata["chapter_id"] = str(chapter_id)

                metadatas.append(metadata)

            current_batch = start // batch_size + 1

            print(
                f"[BGE-M3] Пакет {current_batch}/{total_batches}. "
                f"Фрагментов: {len(batch_texts)}",
                flush=True
            )

            start_time = time.perf_counter()
            embeddings = create_document_embeddings(batch_texts)
            elapsed = time.perf_counter() - start_time

            print(
                f"[BGE-M3] Пакет {current_batch}/{total_batches} "
                f"обработан за {elapsed:.2f} сек.",
                flush=True
            )

            if len(embeddings) != len(batch_texts):
                raise ValueError(
                    "Количество embeddings не совпадает "
                    "с количеством текстовых фрагментов"
                )

            print(
                f"[ChromaDB] Сохраняем пакет {current_batch}/{total_batches}",
                flush=True
            )

            collection.upsert(
                ids=batch_ids,
                documents=batch_texts,
                embeddings=embeddings,
                metadatas=metadatas
            )

            print(
                f"[ChromaDB] Пакет {current_batch}/{total_batches} сохранён",
                flush=True
            )

    except Exception:
        try:
            collection.delete(ids=chunk_ids)
        except Exception:
            logger.exception(
                "Не удалось очистить ChromaDB после ошибки записи"
            )

        raise

    return len(texts)


def get_chunks_by_chapter_ids_from_chroma(
    book_id: str,
    chapter_ids: list[str]
) -> list[dict]:
    """Возвращает все чанки указанных узлов структуры в исходном порядке.

    Передавай сюда ID выбранной темы либо ID главы вместе с ID всех её
    дочерних тем. Сама функция намеренно не вычисляет дерево — это задача
    ChapterRepository.
    """

    book_id = str(book_id).strip()
    normalized_ids = list(dict.fromkeys(
        str(chapter_id).strip()
        for chapter_id in chapter_ids
        if str(chapter_id).strip()
    ))

    if not book_id:
        raise ValueError("Необходимо указать book_id")
    if not normalized_ids:
        raise ValueError("Необходимо указать хотя бы один chapter_id")

    collection = get_chunks_collection()
    result = collection.get(
        where={
            "$and": [
                {"book_id": book_id},
                {"chapter_id": {"$in": normalized_ids}}
            ]
        },
        include=["documents", "metadatas"]
    )

    ids = result.get("ids") or []
    documents = result.get("documents") or []
    metadatas = result.get("metadatas") or []

    chunks = []
    for chunk_id, document, metadata in zip(ids, documents, metadatas):
        metadata = metadata or {}
        position = metadata.get("position")
        page_number = metadata.get("page_number")

        if position is None:
            raise RuntimeError(
                f"У чанка {chunk_id} отсутствует position. "
                "Книгу необходимо переиндексировать."
            )
        if page_number is None:
            raise RuntimeError(
                f"У чанка {chunk_id} отсутствует page_number."
            )

        chunks.append({
            "chunk_id": chunk_id,
            "text": document,
            "book_id": metadata.get("book_id"),
            "chapter_id": metadata.get("chapter_id"),
            "page_number": int(page_number),
            "position": int(position)
        })

    chunks.sort(key=lambda item: item["position"])
    return chunks


def get_chapter_chunks_from_chroma(
    book_id: str,
    chapter_id: str
) -> list[dict]:
    """Совместимый интерфейс для получения чанков одной темы/главы."""

    return get_chunks_by_chapter_ids_from_chroma(book_id, [chapter_id])


def delete_chunks_from_chroma(chunk_ids: list[str]) -> None:
    """Удаляет указанные чанки из ChromaDB."""

    if not chunk_ids:
        return

    collection = get_chunks_collection()
    collection.delete(ids=chunk_ids)


def delete_book_from_chroma(book_id: str) -> None:
    """Удаляет все embeddings книги по metadata book_id.

    Фильтр по book_id дополнительно удаляет векторы, для которых уже нет
    соответствующих строк в SQLite.
    """
    normalized_book_id = str(book_id).strip()
    if not normalized_book_id:
        raise ValueError("Необходимо указать book_id")

    collection = get_chunks_collection()
    collection.delete(where={"book_id": normalized_book_id})
