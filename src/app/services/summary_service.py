import uuid
import logging

from sqlalchemy.orm import Session

from app.core.config import settings

from app.models.summary import Summary
from app.models.chunk import DocumentChunk

from app.repositories.book_repository import BookRepository
from app.repositories.chapter_repository import ChapterRepository
from app.repositories.summary_repository import SummaryRepository

from app.services.retrieval_service import search_chunks

from app.vector_store.collections import (
    get_chunks_by_chapter_ids_from_chroma
)

from app.llm.model_router import get_llm_provider

from app.llm.base import LLMProviderError

from app.llm.prompts.summary import (
    SUMMARY_SYSTEM_PROMPT,
    build_summary_prompt,
    build_partial_summary_prompt,
    build_reduce_summary_prompt,
    build_final_summary_prompt
)


logger = logging.getLogger(__name__)


# --------------------------------------------------
# 1. Разбиение текста на части
# --------------------------------------------------

def _split_long_text(
    text: str,
    max_chars: int
) -> list[str]:

    parts = []

    remaining = text.strip()

    while len(remaining) > max_chars:

        split_position = max(
            remaining.rfind("\n", 0, max_chars),
            remaining.rfind(" ", 0, max_chars)
        )

        # Не допускаем слишком коротких фрагментов.
        if split_position < max_chars // 2:
            split_position = max_chars

        part = remaining[:split_position].strip()

        if part:
            parts.append(part)

        remaining = remaining[split_position:].strip()

    if remaining:
        parts.append(remaining)

    return parts


def _pack_texts(
    texts: list[str],
    max_chars: int
) -> list[str]:
    """
    Группирует текстовые фрагменты, не превышая
    установленный размер одной группы.
    """

    if max_chars <= 0:
        raise ValueError(
            "LLM_SUMMARY_BATCH_CHARS должен быть больше нуля"
        )

    batches = []

    current_parts = []
    current_length = 0

    for text in texts:

        text = text.strip()

        if not text:
            continue

        pieces = _split_long_text(
            text,
            max_chars
        )

        for piece in pieces:

            additional_length = len(piece)

            if current_parts:
                additional_length += 2

            if (
                current_parts
                and current_length + additional_length > max_chars
            ):

                batches.append(
                    "\n\n".join(current_parts)
                )

                current_parts = []
                current_length = 0

            current_parts.append(piece)

            current_length += len(piece) + (
                2 if len(current_parts) > 1 else 0
            )

    if current_parts:
        batches.append(
            "\n\n".join(current_parts)
        )

    return batches


# --------------------------------------------------
# 2. Подготовка текста чанков
# --------------------------------------------------

def _format_chunks(
    chunks: list[dict]
) -> list[str]:

    texts = []

    for chunk in chunks:

        text = chunk.get("text")

        if not text:
            continue

        page_number = chunk.get(
            "page_number",
            chunk.get("page_start")
        )

        if page_number is not None:

            formatted_text = (
                f"[Страница {page_number}]\n"
                f"{text}"
            )

        else:
            formatted_text = text

        texts.append(formatted_text)

    return texts


# --------------------------------------------------
# 3. Генерация саммари через LLM
# --------------------------------------------------

def _summarize_chunks(
    title: str,
    chunks: list[dict],
    query: str | None = None
) -> str:

    if not chunks:
        raise ValueError(
            "Нет текстовых фрагментов для создания саммари"
        )

    provider = get_llm_provider()

    max_chars = settings.LLM_SUMMARY_BATCH_CHARS
    max_tokens = settings.LLM_MAX_OUTPUT_TOKENS

    source_texts = _format_chunks(chunks)

    if not source_texts:
        raise ValueError(
            "Текстовые фрагменты пустые"
        )

    initial_batches = _pack_texts(
        source_texts,
        max_chars
    )

    logger.info(
        "Подготовка саммари '%s'. Чанков: %s, частей: %s",
        title,
        len(chunks),
        len(initial_batches)
    )

    # Если глава небольшая, создаём саммари напрямую.
    if len(initial_batches) == 1:

        logger.info(
            "Глава помещается в одну часть. Прямое саммари."
        )

        return provider.generate(
            system_prompt=SUMMARY_SYSTEM_PROMPT,
            user_prompt=build_summary_prompt(
                title=title,
                source_text=initial_batches[0],
                query=query
            ),
            max_tokens=max_tokens
        )

    # ----------------------------------------------
    # MAP: создаём промежуточные саммари.
    # ----------------------------------------------

    logger.info(
        "MAP: создание промежуточных саммари. Частей: %s",
        len(initial_batches)
    )

    partial_summaries = []

    total_parts = len(initial_batches)

    for index, batch in enumerate(
        initial_batches,
        start=1
    ):

        logger.info(
            "Обработка части %s/%s для '%s'",
            index,
            total_parts,
            title
        )

        partial_summary = provider.generate(
            system_prompt=SUMMARY_SYSTEM_PROMPT,
            user_prompt=build_partial_summary_prompt(
                title=title,
                source_text=batch,
                part_number=index,
                total_parts=total_parts,
                query=query
            ),
            max_tokens=max_tokens
        )

        partial_summaries.append(partial_summary)

    # ----------------------------------------------
    # REDUCE: объединяем промежуточные саммари.
    # ----------------------------------------------

    logger.info(
        "REDUCE: объединение промежуточных саммари"
    )

    max_reduce_rounds = 8

    for round_number in range(
        1,
        max_reduce_rounds + 1
    ):

        reduce_batches = _pack_texts(
            partial_summaries,
            max_chars
        )

        # Все промежуточные саммари помещаются в один запрос.
        if len(reduce_batches) == 1:

            logger.info(
                "Финальное объединение саммари для '%s'",
                title
            )

            return provider.generate(
                system_prompt=SUMMARY_SYSTEM_PROMPT,
                user_prompt=build_final_summary_prompt(
                    title=title,
                    summaries=reduce_batches[0],
                    query=query
                ),
                max_tokens=max_tokens
            )

        logger.info(
            "Раунд объединения %s. Групп: %s",
            round_number,
            len(reduce_batches)
        )

        new_summaries = []

        for batch in reduce_batches:

            summary = provider.generate(
                system_prompt=SUMMARY_SYSTEM_PROMPT,
                user_prompt=build_reduce_summary_prompt(
                    title=title,
                    summaries=batch,
                    query=query
                ),
                max_tokens=max_tokens
            )

            new_summaries.append(summary)

        partial_summaries = new_summaries

    raise LLMProviderError(
        "Не удалось завершить объединение промежуточных саммари"
    )


# --------------------------------------------------
# 4. Генерация саммари выбранных глав
# --------------------------------------------------

def _generate_chapter_summaries(
    db: Session,
    book_id: str,
    chapter_ids: list[str]
) -> list[Summary]:

    chapters = ChapterRepository.get_by_book(
        db,
        book_id
    )

    chapters_by_id = {
        chapter.id: chapter
        for chapter in chapters
    }

    provider = get_llm_provider()

    summaries = []

    for selected_id in chapter_ids:

        chapter = chapters_by_id.get(selected_id)

        if chapter is None:

            raise ValueError(
                f"Глава {selected_id} не найдена в книге"
            )

        logger.info(
            "Создание саммари главы: %s (%s)",
            chapter.title,
            chapter.id
        )

        # Получаем выбранную главу вместе со всеми потомками.
        descendant_ids = ChapterRepository.get_descendant_ids(
            db=db,
            book_id=book_id,
            chapter_ids=[selected_id]
        )

        # Получаем ВСЕ чанки из ChromaDB.
        # Семантический поиск здесь не используется.
        chunks = get_chunks_by_chapter_ids_from_chroma(
            book_id=book_id,
            chapter_ids=descendant_ids
        )

        if not chunks:

            raise ValueError(
                f"Для главы '{chapter.title}' "
                "не найдены текстовые фрагменты в ChromaDB"
            )

        content = _summarize_chunks(
            title=chapter.title,
            chunks=chunks
        )

        summary = Summary(
            id=str(uuid.uuid4()),
            book_id=book_id,
            chapter_id=selected_id,
            title=chapter.title,
            content=content,
            source_type="chapter",
            query=None,
            model_name=provider.model_name,
            chunk_count=len(chunks)
        )

        summaries.append(summary)

    return summaries


# --------------------------------------------------
# 5. Генерация саммари всей книги
# --------------------------------------------------

def _generate_book_summary(db: Session, book) -> Summary:
    """Формирует саммари по всем сохранённым чанкам книги в порядке документа."""
    rows = db.query(DocumentChunk).filter(
        DocumentChunk.book_id == book.id
    ).order_by(
        DocumentChunk.position.asc()
    ).all()

    chunks = [
        {
            "text": row.text,
            "page_number": row.page_start,
        }
        for row in rows
        if row.text and row.text.strip()
    ]

    if not chunks:
        raise ValueError("В книге не найдены текстовые фрагменты для саммари")

    title = book.title or "Саммари книги"
    content = _summarize_chunks(title=title, chunks=chunks)
    provider = get_llm_provider()

    return Summary(
        id=str(uuid.uuid4()),
        book_id=book.id,
        chapter_id=None,
        title=f"Саммари: {title}",
        content=content,
        source_type="book",
        query=None,
        model_name=provider.model_name,
        chunk_count=len(chunks),
    )


# --------------------------------------------------
# 6. Генерация саммари по текстовому запросу
# --------------------------------------------------

def _generate_query_summary(
    book_id: str,
    query: str,
    top_k: int
) -> Summary:

    logger.info(
        "Создание саммари по текстовому запросу: %s",
        query
    )

    # Здесь используется семантический поиск.
    chunks = search_chunks(
        query=query,
        book_id=book_id,
        mode="book",
        top_k=top_k
    )

    if not chunks:
        raise ValueError(
            "По запросу не найдено релевантных фрагментов"
        )

    title = f"Саммари по запросу: {query[:450]}"

    content = _summarize_chunks(
        title=title,
        chunks=chunks,
        query=query
    )

    provider = get_llm_provider()

    return Summary(
        id=str(uuid.uuid4()),
        book_id=book_id,
        chapter_id=None,
        title=title,
        content=content,
        source_type="query",
        query=query,
        model_name=provider.model_name,
        chunk_count=len(chunks)
    )


# --------------------------------------------------
# 6. Главная функция сервиса
# --------------------------------------------------

def generate_summaries(
    db: Session,
    request
) -> tuple[str, list[Summary]]:

    book = BookRepository.get_by_id(
        db,
        request.book_id
    )

    if not book:
        raise LookupError("Книга не найдена")

    if book.processing_status != "completed":

        raise ValueError(
            "Обработка книги ещё не завершена. "
            "Генерация саммари пока невозможна."
        )

    summaries = []

    try:

        if request.chapter_ids:

            mode = "chapters"

            summaries = _generate_chapter_summaries(
                db=db,
                book_id=request.book_id,
                chapter_ids=request.chapter_ids
            )

        elif request.query and request.query.strip():

            mode = "query"

            summaries = [
                _generate_query_summary(
                    book_id=request.book_id,
                    query=request.query.strip(),
                    top_k=request.top_k
                )
            ]

        else:

            # Пустой выбор глав означает всю книгу, а не пустой семантический запрос.
            mode = "book"
            summaries = [_generate_book_summary(db=db, book=book)]

        # Сохраняем результаты только после успешной генерации.
        for summary in summaries:

            SummaryRepository.create(
                db,
                summary
            )

        db.commit()

        for summary in summaries:
            db.refresh(summary)

        logger.info(
            "Создание саммари завершено. "
            "Книга: %s, режим: %s, результатов: %s",
            request.book_id,
            mode,
            len(summaries)
        )

        return mode, summaries

    except Exception:

        db.rollback()

        logger.exception(
            "Ошибка при создании саммари для книги %s",
            request.book_id
        )

        raise