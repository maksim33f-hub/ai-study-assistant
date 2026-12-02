import logging

from sqlalchemy.orm import Session

from app.database.connection import SessionLocal
from app.llm.chat_client import generate_chat_completion
from app.llm.prompts_chat import CHAT_SYSTEM_PROMPT
from app.models.book import Book
from app.models.chapter import Chapter
from app.models.chunk import DocumentChunk
from app.repositories.book_repository import BookRepository
from app.repositories.chapter_repository import ChapterRepository
from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    ChatSource,
    ChatSourceDetail,
)
from app.services.retrieval_service import search_chunks

logger = logging.getLogger(__name__)


NO_RESULTS_ANSWER = (
    "В выбранной книге не удалось найти достаточно релевантных фрагментов "
    "для ответа. Попробуй переформулировать вопрос или выбрать другие главы."
)


def _load_chunk_metadata(
    db: Session,
    chunk_ids: list[str]
) -> dict[str, tuple[DocumentChunk, str | None]]:
    if not chunk_ids:
        return {}

    rows = db.query(
        DocumentChunk,
        Chapter.title
    ).outerjoin(
        Chapter,
        DocumentChunk.chapter_id == Chapter.id
    ).filter(
        DocumentChunk.id.in_(chunk_ids)
    ).all()

    return {
        chunk.id: (chunk, chapter_title)
        for chunk, chapter_title in rows
    }


def _build_sources(
    db: Session,
    book_id: str,
    retrieved_chunks: list[dict]
) -> tuple[list[ChatSource], str]:
    chunk_ids = [str(item["chunk_id"]) for item in retrieved_chunks]
    metadata_by_id = _load_chunk_metadata(db, chunk_ids)

    sources: list[ChatSource] = []
    context_parts: list[str] = []

    for index, item in enumerate(retrieved_chunks, start=1):
        chunk_id = str(item["chunk_id"])
        chunk_record = metadata_by_id.get(chunk_id)
        db_chunk, chapter_title = chunk_record if chunk_record else (None, None)

        page_number = int(item.get("page_number") or 1)
        page_start = int(db_chunk.page_start) if db_chunk else page_number
        page_end = int(db_chunk.page_end) if db_chunk else page_number
        chapter_id = (
            db_chunk.chapter_id
            if db_chunk
            else item.get("chapter_id")
        )
        chunk_text = (
            db_chunk.text
            if db_chunk
            else str(item.get("text") or "")
        )

        source_id = f"S{index}"
        excerpt = " ".join(chunk_text.split())[:600]
        source_url = f"/api/v1/chat/sources/{chunk_id}"

        sources.append(
            ChatSource(
                source_id=source_id,
                chunk_id=chunk_id,
                book_id=book_id,
                chapter_id=chapter_id,
                chapter_title=chapter_title,
                page_start=page_start,
                page_end=page_end,
                excerpt=excerpt,
                distance=float(item.get("distance", 0.0)),
                url=source_url,
            )
        )

        chapter_label = chapter_title or "Раздел не определён"
        page_label = (
            str(page_start)
            if page_start == page_end
            else f"{page_start}–{page_end}"
        )
        context_parts.append(
            f"[{source_id}] Глава/раздел: {chapter_label}\n"
            f"Страницы: {page_label}\n"
            f"Фрагмент книги:\n{chunk_text}"
        )

    return sources, "\n\n".join(context_parts)


def _build_messages(request: ChatRequest, context: str) -> list[dict[str, str]]:
    messages: list[dict[str, str]] = [
        {"role": "system", "content": CHAT_SYSTEM_PROMPT}
    ]

    # Клиент присылает историю только текущего диалога; ограничение схемы
    # не позволяет передать бесконечно длинную переписку.
    for item in request.history[-8:]:
        messages.append({
            "role": item.role,
            "content": item.content,
        })

    user_content = (
        f"Вопрос пользователя:\n{request.message}\n\n"
        f"Найденные фрагменты книги:\n{context}\n\n"
        "Подготовь ответ по этим материалам и поставь маркеры [S1], [S2] "
        "рядом с утверждениями, которые они подтверждают."
    )
    messages.append({"role": "user", "content": user_content})
    return messages


def answer_question(request: ChatRequest) -> ChatResponse:
    """Выполняет RAG-поиск и формирует ответ с проверяемыми источниками."""
    db = SessionLocal()
    try:
        book = BookRepository.get_by_id(db, request.book_id)
        if not book:
            raise LookupError("Книга не найдена")

        # При выборе родительского узла включаем также все вложенные темы.
        # Сам семантический поиск остаётся прежним и работает через ChromaDB.
        search_chapter_ids = request.chapter_ids
        if request.mode == "chapters" and request.chapter_ids:
            search_chapter_ids = ChapterRepository.get_descendant_ids(
                db,
                request.book_id,
                request.chapter_ids,
            )

        retrieved_chunks = search_chunks(
            query=request.message,
            book_id=request.book_id,
            mode=request.mode,
            chapter_ids=search_chapter_ids,
            top_k=request.top_k,
        )

        if not retrieved_chunks:
            return ChatResponse(
                query=request.message,
                book_id=request.book_id,
                mode=request.mode,
                chapter_ids=request.chapter_ids,
                answer=NO_RESULTS_ANSWER,
                total_sources=0,
                sources=[],
            )

        sources, context = _build_sources(
            db=db,
            book_id=request.book_id,
            retrieved_chunks=retrieved_chunks,
        )

        messages = _build_messages(request, context)
        answer = generate_chat_completion(messages)

        return ChatResponse(
            query=request.message,
            book_id=request.book_id,
            mode=request.mode,
            chapter_ids=request.chapter_ids,
            answer=answer,
            total_sources=len(sources),
            sources=sources,
        )
    finally:
        db.close()


def get_source_detail(chunk_id: str) -> ChatSourceDetail:
    """Возвращает полный текст чанка по ссылке из ответа чата."""
    db = SessionLocal()
    try:
        row = db.query(
            DocumentChunk,
            Chapter.title
        ).outerjoin(
            Chapter,
            DocumentChunk.chapter_id == Chapter.id
        ).filter(
            DocumentChunk.id == chunk_id
        ).first()

        if not row:
            raise LookupError("Источник не найден")

        chunk, chapter_title = row
        return ChatSourceDetail(
            chunk_id=chunk.id,
            book_id=chunk.book_id,
            chapter_id=chunk.chapter_id,
            chapter_title=chapter_title,
            page_start=chunk.page_start,
            page_end=chunk.page_end,
            text=chunk.text,
        )
    finally:
        db.close()
