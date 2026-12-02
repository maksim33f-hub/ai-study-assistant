import logging

from app.core.config import settings
from app.vector_store.embedding_service import create_query_embedding
from app.vector_store.collections import get_chunks_collection
from app.vector_store.filters import SearchMode, build_search_filter


logger = logging.getLogger(__name__)


def search_chunks(
    query: str,
    book_id: str,
    mode: SearchMode = "book",
    chapter_ids: list[str] | None = None,
    top_k: int = 5
) -> list[dict]:
    """Ищет релевантные чанки и отсекает результаты с большим distance."""

    query = query.strip()
    book_id = str(book_id).strip()

    if not query:
        raise ValueError("Поисковый запрос не может быть пустым")

    if not book_id:
        raise ValueError("Необходимо указать book_id")

    if top_k <= 0:
        raise ValueError("Количество результатов должно быть больше нуля")

    max_distance = float(settings.RAG_MAX_DISTANCE)
    candidate_multiplier = int(settings.RAG_CANDIDATE_MULTIPLIER)

    if not 0 <= max_distance <= 2:
        raise ValueError("RAG_MAX_DISTANCE должен находиться в диапазоне от 0 до 2")

    if candidate_multiplier < 1:
        raise ValueError("RAG_CANDIDATE_MULTIPLIER должен быть не меньше 1")

    query_embedding = create_query_embedding(query)

    where_filter = build_search_filter(
        book_id=book_id,
        mode=mode,
        chapter_ids=chapter_ids
    )

    collection = get_chunks_collection()
    collection_count = collection.count()

    if collection_count == 0:
        logger.info("ChromaDB не содержит чанков")
        return []

    # Берём расширенный список кандидатов, так как часть из них
    # будет удалена по порогу distance.
    candidate_k = min(
        collection_count,
        top_k * candidate_multiplier
    )

    logger.info(
        "Выполняется RAG-поиск. book_id=%s, mode=%s, "
        "candidate_k=%s, top_k=%s, max_distance=%.3f",
        book_id,
        mode,
        candidate_k,
        top_k,
        max_distance
    )

    search_result = collection.query(
        query_embeddings=[query_embedding],
        n_results=candidate_k,
        where=where_filter,
        include=["documents", "metadatas", "distances"]
    )

    ids = search_result.get("ids") or [[]]
    if not ids or not ids[0]:
        logger.info("Поисковые результаты не найдены")
        return []

    chunk_ids = ids[0]
    documents = (search_result.get("documents") or [[]])[0]
    metadatas = (search_result.get("metadatas") or [[]])[0]
    distances = (search_result.get("distances") or [[]])[0]

    results = []
    rejected_count = 0

    for index, chunk_id in enumerate(chunk_ids):
        text = documents[index]
        metadata = metadatas[index] or {}
        distance = float(distances[index])

        # В ChromaDB используется cosine distance: меньшее значение
        # означает более близкий вектор.
        if distance > max_distance:
            rejected_count += 1
            continue

        page_number = metadata.get("page_number")
        if page_number is None:
            raise RuntimeError(
                f"У чанка {chunk_id} отсутствует page_number"
            )

        results.append({
            "chunk_id": chunk_id,
            "text": text,
            "book_id": metadata.get("book_id"),
            "chapter_id": metadata.get("chapter_id"),
            "page_number": int(page_number),
            "distance": distance
        })

    results = results[:top_k]
    for rank, result in enumerate(results, start=1):
        result["rank"] = rank

    logger.info(
        "RAG-поиск завершён. Кандидатов: %s, отброшено: %s, "
        "оставлено: %s",
        len(chunk_ids),
        rejected_count,
        len(results)
    )

    return results
