import logging
import re
from typing import Any

from sqlalchemy.orm import Session

from app.database.connection import SessionLocal
from app.llm.chat_client import (
    generate_chat_completion,
    LLMProviderError as ChatLLMProviderError,
)
from app.llm.base import LLMProviderError as BaseLLMProviderError
from app.llm.prompts_chat import CHAT_SYSTEM_PROMPT
from app.models.chapter import Chapter
from app.models.chunk import DocumentChunk
from app.repositories.book_repository import BookRepository
from app.repositories.chapter_repository import ChapterRepository
from app.repositories.summary_repository import SummaryRepository
from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    ChatSource,
    ChatSourceDetail,
)
from app.services.retrieval_service import search_chunks

logger = logging.getLogger(__name__)

NO_RESULTS_ANSWER = (
    "В сохранённых саммари и найденных фрагментах книги не удалось найти "
    "достаточно информации для ответа. Попробуй уточнить вопрос или выбрать "
    "другие главы."
)

# Ограничиваем объём саммари, передаваемый модели за один запрос.
MAX_SUMMARIES_IN_CONTEXT = 5
MAX_SUMMARY_CONTEXT_CHARS = 18_000

_RUSSIAN_STOP_WORDS = {
    "а", "без", "бы", "был", "была", "были", "быть", "в", "вам",
    "вас", "весь", "во", "вот", "все", "всё", "всего", "вы", "где",
    "да", "для", "до", "его", "ее", "её", "если", "есть", "ещё",
    "же", "за", "здесь", "и", "из", "или", "им", "их", "к", "как",
    "ко", "когда", "который", "кто", "ли", "либо", "мне", "может",
    "мы", "на", "над", "нам", "нас", "не", "него", "нее", "неё",
    "нет", "ни", "них", "но", "ну", "о", "об", "однако", "он",
    "она", "они", "оно", "от", "перед", "по", "под", "после", "при",
    "про", "с", "со", "так", "также", "там", "те", "тем", "то", "того",
    "тоже", "только", "том", "ты", "у", "уже", "хотя", "чего", "чем",
    "что", "чтобы", "эта", "эти", "это", "этой", "этом", "этот", "я",
    "объясни", "объяснить", "подробнее", "расскажи", "поясни", "пожалуйста",
}


def _tokenize(value: str) -> set[str]:
    """Выделяет содержательные слова для лёгкого ранжирования саммари."""
    tokens = re.findall(r"[0-9a-zа-яё]{2,}", (value or "").casefold())
    return {
        token for token in tokens
        if token not in _RUSSIAN_STOP_WORDS and len(token) > 2
    }


def _load_chunk_metadata(
    db: Session,
    chunk_ids: list[str],
) -> dict[str, tuple[DocumentChunk, str | None]]:
    if not chunk_ids:
        return {}

    rows = db.query(
        DocumentChunk,
        Chapter.title,
    ).outerjoin(
        Chapter,
        DocumentChunk.chapter_id == Chapter.id,
    ).filter(
        DocumentChunk.id.in_(chunk_ids),
    ).all()

    return {
        chunk.id: (chunk, chapter_title)
        for chunk, chapter_title in rows
    }


def _build_sources(
    db: Session,
    book_id: str,
    retrieved_chunks: list[dict[str, Any]],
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
        chapter_id = db_chunk.chapter_id if db_chunk else item.get("chapter_id")
        chunk_text = db_chunk.text if db_chunk else str(item.get("text") or "")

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
            f"[Источник {source_id}] Глава/раздел: {chapter_label}\n"
            f"Страницы: {page_label}\n"
            f"Фрагмент исходной книги:\n{chunk_text}"
        )

    return sources, "\n\n".join(context_parts)


def _load_relevant_summaries(
    db: Session,
    book_id: str,
    query: str,
    mode: str,
    chapter_ids: list[str] | None,
) -> list[Any]:
    """Загружает сохранённые саммари книги и выбирает подходящие вопросу.

    В режиме chapters учитывает выбранные главы и всех их потомков.
    В режиме book выбирает наиболее близкие по словам саммари всей книги.
    Если формулировка вопроса короткая (например, «объясни подробнее»),
    оставляет несколько последних/первых записей в порядке репозитория.
    """
    summaries = SummaryRepository.get_by_book(db, book_id) or []
    summaries = [
        item for item in summaries
        if str(getattr(item, "content", "") or "").strip()
    ]

    if mode == "chapters" and chapter_ids:
        allowed_chapter_ids = set(chapter_ids)
        summaries = [
            item for item in summaries
            if getattr(item, "chapter_id", None) is not None
            and str(item.chapter_id) in allowed_chapter_ids
        ]

    if not summaries:
        return []

    query_tokens = _tokenize(query)

    scored: list[tuple[int, int, Any]] = []
    for index, item in enumerate(summaries):
        title = str(getattr(item, "title", "") or "")
        content = str(getattr(item, "content", "") or "")
        title_tokens = _tokenize(title)
        content_tokens = _tokenize(content)

        title_overlap = len(query_tokens & title_tokens)
        content_overlap = len(query_tokens & content_tokens)
        score = title_overlap * 4 + content_overlap

        # Простое точное совпадение фразы также учитывается.
        normalized_query = " ".join((query or "").casefold().split())
        normalized_content = " ".join(content.casefold().split())
        if len(normalized_query) >= 5 and normalized_query in normalized_content:
            score += 12

        scored.append((score, index, item))

    scored.sort(key=lambda row: (row[0], row[1]), reverse=True)

    # При наличии содержательных совпадений отбираем лучшие саммари.
    relevant = [row[2] for row in scored if row[0] > 0]
    if relevant:
        return relevant[:MAX_SUMMARIES_IN_CONTEXT]

    # Для коротких указательных вопросов («а почему это так?») семантический
    # смысл обычно находится в истории диалога. Даём модели небольшой контекст
    # саммари, чтобы она могла продолжить объяснение.
    fallback = [row[2] for row in scored]
    return fallback[:MAX_SUMMARIES_IN_CONTEXT]


def _build_summary_context(summaries: list[Any]) -> str:
    if not summaries:
        return ""

    sections: list[str] = []
    remaining = MAX_SUMMARY_CONTEXT_CHARS

    for index, summary in enumerate(summaries, start=1):
        title = str(getattr(summary, "title", "Саммари без названия") or "Саммари без названия")
        content = str(getattr(summary, "content", "") or "").strip()
        chapter_id = getattr(summary, "chapter_id", None)
        source_type = getattr(summary, "source_type", "")

        header = f"[Сохранённое саммари {index}] {title}"
        if chapter_id:
            header += f" (chapter_id: {chapter_id})"
        if source_type:
            header += f"; тип: {source_type}"

        section = f"{header}\n{content}"
        if len(section) > remaining:
            if remaining <= len(header) + 100:
                break
            section = section[:remaining]

        sections.append(section)
        remaining -= len(section) + 2
        if remaining <= 0:
            break

    return "\n\n".join(sections)


def _build_messages(
    request: ChatRequest,
    book_context: str,
    summary_context: str,
) -> list[dict[str, str]]:
    messages: list[dict[str, str]] = [
        {"role": "system", "content": CHAT_SYSTEM_PROMPT},
        {
            "role": "system",
            "content": (
                "В этом диалоге доступны два вида контекста: фрагменты "
                "исходной книги и сохранённые саммари. Если вопрос относится "
                "к изложению саммари, обязательно используй саммари и помогай "
                "пользователю понять идею: объясняй термины, ход рассуждения, "
                "причины, связи и примеры. Не отвечай, что фрагментов не найдено, "
                "если нужная информация есть в саммари. Саммари является "
                "вспомогательным учебным изложением, а не дословной цитатой книги. "
                "Маркеры [S1], [S2] разрешено ставить только рядом с утверждениями, "
                "подтверждаемыми соответствующими фрагментами исходной книги. "
                "Не выдумывай номера страниц и ссылки. Если ответ основан только "
                "на саммари, отвечай без маркеров [S#]. Если саммари и исходный "
                "фрагмент различаются, укажи это и отдай приоритет исходному тексту."
            ),
        },
    ]

    for item in request.history[-8:]:
        messages.append({
            "role": item.role,
            "content": item.content,
        })

    context_parts = []
    if summary_context:
        context_parts.append(
            "СОХРАНЁННЫЕ САММАРИ ПО ЭТОЙ КНИГЕ:\n"
            f"{summary_context}"
        )
    if book_context:
        context_parts.append(
            "НАЙДЕННЫЕ ФРАГМЕНТЫ ИСХОДНОЙ КНИГИ:\n"
            f"{book_context}"
        )

    context = "\n\n".join(context_parts) or "Подходящий контекст не найден."
    user_content = (
        f"Вопрос пользователя:\n{request.message}\n\n"
        f"Материалы для ответа:\n{context}\n\n"
        "Подготовь понятное, содержательное объяснение. Если пользователь "
        "просит объяснить фразу или идею из саммари, разбери её по шагам и "
        "свяжи с темой книги. Используй маркеры [S1], [S2] только для "
        "подтверждённых фрагментами книги утверждений."
    )
    messages.append({"role": "user", "content": user_content})
    return messages


def answer_question(request: ChatRequest) -> ChatResponse:
    """Отвечает по исходным фрагментам книги и сохранённым саммари."""
    db = SessionLocal()
    try:
        book = BookRepository.get_by_id(db, request.book_id)
        if not book:
            raise LookupError("Книга не найдена")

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

        # Саммари хранятся отдельно от чанков ChromaDB. Подмешиваем их
        # в контекст, чтобы чат мог объяснять уже сформированное саммари.
        relevant_summaries = _load_relevant_summaries(
            db=db,
            book_id=request.book_id,
            query=" ".join(
                [request.message]
                + [item.content for item in request.history[-4:]]
            ),
            mode=request.mode,
            chapter_ids=search_chapter_ids,
        )
        summary_context = _build_summary_context(relevant_summaries)

        sources, book_context = _build_sources(
            db=db,
            book_id=request.book_id,
            retrieved_chunks=retrieved_chunks,
        )

        # Возвращаем сообщение об отсутствии материалов только если нет
        # ни релевантных чанков исходной книги, ни сохранённых саммари.
        if not book_context and not summary_context:
            return ChatResponse(
                query=request.message,
                book_id=request.book_id,
                mode=request.mode,
                chapter_ids=request.chapter_ids,
                answer=NO_RESULTS_ANSWER,
                total_sources=0,
                sources=[],
            )

        messages = _build_messages(
            request=request,
            book_context=book_context,
            summary_context=summary_context,
        )

        try:
            answer = generate_chat_completion(messages)
        except (BaseLLMProviderError, ChatLLMProviderError):
            raise
        except Exception as error:
            logger.exception("Необработанная ошибка при вызове LLM из RAG-чата")
            raise BaseLLMProviderError(
                "Не удалось получить ответ от LLM API"
            ) from error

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
            Chapter.title,
        ).outerjoin(
            Chapter,
            DocumentChunk.chapter_id == Chapter.id,
        ).filter(
            DocumentChunk.id == chunk_id,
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
