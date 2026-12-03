import os
import uuid
import logging
from pathlib import Path
import time

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.config import settings
from app.database.connection import SessionLocal

from app.models.book import Book
from app.models.chapter import Chapter
from app.models.chunk import DocumentChunk

from app.repositories.book_repository import BookRepository
from app.repositories.chapter_repository import ChapterRepository
from app.repositories.chunk_repository import ChunkRepository

from app.document_processing.loaders.pdf_loader import load_pdf
from app.document_processing.structure_extractor import extract_structure
from app.document_processing.chunker import chunk_pages

from app.vector_store.collections import (
    save_chunks_to_chroma,
    delete_chunks_from_chroma
)


logger = logging.getLogger(__name__)


def recover_interrupted_books() -> int:
    """Помечает незавершённые фоновые задачи как прерванные при перезапуске.

    FastAPI BackgroundTasks не сохраняет очередь между перезапусками процесса,
    поэтому книги со статусами pending/processing не могут продолжить
    обработку автоматически после старта приложения.
    """
    db = SessionLocal()
    try:
        interrupted_books = db.query(Book).filter(
            Book.processing_status.in_(("pending", "processing"))
        ).all()

        if not interrupted_books:
            return 0

        for book in interrupted_books:
            book.processing_status = "failed"

        db.commit()
        recovered_count = len(interrupted_books)
        logger.warning(
            "При запуске помечено как failed незавершённых книг: %s",
            recovered_count,
        )
        return recovered_count
    except Exception:
        db.rollback()
        logger.exception(
            "Не удалось восстановить статусы прерванных загрузок книг"
        )
        raise
    finally:
        db.close()


async def _save_upload(upload: UploadFile, path: Path):
    max_size = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    first_part = await upload.read(1024 * 1024)

    if not first_part.startswith(b"%PDF-"):
        raise ValueError("Файл не является корректным PDF.")

    total_size = len(first_part)

    if total_size > max_size:
        raise ValueError("PDF превышает допустимый размер.")

    with path.open("wb") as destination:
        destination.write(first_part)

        while True:
            part = await upload.read(1024 * 1024)

            if not part:
                break

            total_size += len(part)

            if total_size > max_size:
                raise ValueError("PDF превышает допустимый размер.")

            destination.write(part)



# --------------------------------------------------
# 1. Принимаем PDF и сохраняем запись о книге.
# --------------------------------------------------

async def ingest_pdf(upload: UploadFile, db: Session):
    original_filename = (
        (upload.filename or "book.pdf")
        .replace("\\", "/")
        .split("/")[-1]
    )

    if Path(original_filename).suffix.lower() != ".pdf":
        raise ValueError("Поддерживаются только PDF-файлы.")

    book_id = str(uuid.uuid4())

    settings.BOOKS_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    temp_path = settings.BOOKS_DIR / f"{book_id}.upload"
    final_path = settings.BOOKS_DIR / f"{book_id}.pdf"

    try:
        # Сохраняем PDF.
        await _save_upload(upload, temp_path)

        os.replace(temp_path, final_path)

        # Пока используем имя файла как название книги.
        title = Path(original_filename).stem

        # Создаём запись в SQLite.
        book = Book(
            id=book_id,
            title=title,
            original_filename=original_filename,
            file_path=str(final_path),
            page_count=0,
            structure_source="manual_required",
            processing_status="pending"
        )

        BookRepository.create(db, book)

        # Сразу сохраняем запись.
        db.commit()

        return {
            "id": book_id,
            "title": title,
            "original_filename": original_filename,
            "processing_status": "pending"
        }

    except Exception:
        db.rollback()

        temp_path.unlink(missing_ok=True)
        final_path.unlink(missing_ok=True)

        raise


# --------------------------------------------------
# 2. Фоновая обработка сохранённой книги.
# --------------------------------------------------

def process_book(book_id: str):
    print(
        f"[BACKGROUND] Задача запущена для книги {book_id}",
        flush=True
    )
    db = SessionLocal()

    chroma_chunk_ids = []

    try:
        book = BookRepository.get_by_id(db, book_id)
        print(
            f"[BACKGROUND] Книга найдена: {book is not None}",
            flush=True
        )
        if not book:
            logger.error(
                "Книга %s не найдена для фоновой обработки",
                book_id
            )
            return

        # Меняем статус на processing.
        book.processing_status = "processing"
        db.commit()
        print(
            "[BACKGROUND] Статус processing сохранён в SQLite",
            flush=True
        )

        logger.info(
            "Начата обработка книги: %s",
            book.original_filename
        )

        # Извлекаем текст из PDF.

        # Извлекаем текст из PDF.
        # Этап 1. Извлечение текста из PDF.
        stage_start = time.perf_counter()

        print("[BACKGROUND] 1/5: Начинаем чтение PDF", flush=True)

        pdf_document = load_pdf(book.file_path)

        print(
            f"[BACKGROUND] 1/5: PDF прочитан. "
            f"Страниц: {pdf_document.page_count}. "
            f"Время: {time.perf_counter() - stage_start:.2f} сек.",
            flush=True
        )

        # Этап 2. Определение иерархической структуры.
        stage_start = time.perf_counter()

        print("[BACKGROUND] 2/5: Начинаем извлечение структуры", flush=True)

        candidates = extract_structure(pdf_document)

        print(
            f"[BACKGROUND] 2/5: Структура извлечена. "
            f"Найдено узлов: {len(candidates)}. "
            f"Время: {time.perf_counter() - stage_start:.2f} сек.",
            flush=True
        )

        unknown_positions = sum(
            candidate.start_offset is None
            for candidate in candidates
        )

        if unknown_positions:
            logger.warning(
                "У %s из %s узлов структуры не найдено точное положение "
                "заголовка внутри страницы книги %s. Для таких страниц "
                "назначение чанков выполняется с пониженной точностью.",
                unknown_positions,
                len(candidates),
                book_id
            )

        # Этап 3. Разбиение документа на чанки.
        stage_start = time.perf_counter()

        print("[BACKGROUND] 3/5: Начинаем разбиение на чанки", flush=True)

        chunks = chunk_pages(
            pdf_document.pages,
            chunk_size=settings.CHUNK_SIZE_TOKENS,
            overlap=settings.CHUNK_OVERLAP_TOKENS,
            chapter_candidates=candidates
        )

        print(
            f"[BACKGROUND] 3/5: Чанки созданы. "
            f"Количество: {len(chunks)}. "
            f"Время: {time.perf_counter() - stage_start:.2f} сек.",
            flush=True
        )

        # Сохраняем название по исходному имени загруженного PDF.
        # Встроенные метаданные PDF могут содержать технические имена
        # (например, '# matprob.dvi'), поэтому не используем их как title.

        book.page_count = pdf_document.page_count

        book.structure_source = (
            candidates[0].source
            if candidates
            else "manual_required"
        )

        # Создаём узлы дерева структуры в порядке «родитель раньше ребёнка».
        chapter_models = []

        for candidate_index, candidate in enumerate(candidates):
            parent = None
            parent_index = getattr(candidate, "parent_index", None)

            if parent_index is not None:
                if not 0 <= parent_index < candidate_index:
                    raise ValueError(
                        "Некорректная ссылка parent_index у структуры: "
                        f"candidate={candidate_index}, parent={parent_index}"
                    )
                parent = chapter_models[parent_index]

            chapter_models.append(
                Chapter(
                    id=str(uuid.uuid4()),
                    book_id=book_id,
                    title=candidate.title,
                    level=candidate.level,
                    start_page=candidate.start_page,
                    end_page=candidate.end_page,
                    source=candidate.source,
                    sort_order=getattr(candidate, "sort_order", candidate_index),
                    parent=parent
                )
            )

        # Создаём модели текстовых фрагментов.
        chunk_models = []

        for position, chunk in enumerate(chunks):
            chapter_id = None

            if chunk.chapter_index is not None:
                if not 0 <= chunk.chapter_index < len(chapter_models):
                    raise ValueError(
                        f"Некорректный индекс главы у чанка: "
                        f"{chunk.chapter_index}"
                    )

                chapter_id = chapter_models[chunk.chapter_index].id

            chunk_models.append(
                DocumentChunk(
                    id=str(uuid.uuid4()),
                    book_id=book_id,
                    chapter_id=chapter_id,
                    text=chunk.text,
                    page_start=chunk.page_number,
                    page_end=chunk.page_number,
                    position=position
                )
            )

        # Подготавливаем данные для ChromaDB.
        chroma_chunk_ids = [
            chunk.id for chunk in chunk_models
        ]

        texts = [
            chunk.text for chunk in chunk_models
        ]

        chapter_ids = [
            chunk.chapter_id for chunk in chunk_models
        ]

        page_numbers = [
            chunk.page_start for chunk in chunk_models
        ]

        positions = [
            chunk.position for chunk in chunk_models
        ]

        chunks_without_chapter = sum(
            chunk.chapter_id is None for chunk in chunk_models
        )

        if chunks_without_chapter:
            logger.warning(
                "У %s из %s чанков не определена глава для книги %s",
                chunks_without_chapter,
                len(chunk_models),
                book_id
            )
            print(
                f"[BACKGROUND] Подготовка завершена. "
                f"Глав: {len(chapter_models)}, "
                f"чанков: {len(chunk_models)}",
                flush=True
            )

        # Сохраняем главы и фрагменты в SQLite.
        stage_start = time.perf_counter()

        print("[BACKGROUND] 4/5: Начинаем сохранение в SQLite", flush=True)

        if chapter_models:
            ChapterRepository.create_many(db, chapter_models)

        if chunk_models:
            ChunkRepository.create_many(db, chunk_models)

        db.commit()

        print(
            f"[BACKGROUND] 4/5: SQLite сохранена. "
            f"Время: {time.perf_counter() - stage_start:.2f} сек.",
            flush=True
        )

        # Создаём embeddings и сохраняем их в ChromaDB.
        stage_start = time.perf_counter()

        print(
            f"[BACKGROUND] 5/5: Начинаем сохранение в ChromaDB. "
            f"Чанков: {len(texts)}",
            flush=True
        )

        vector_count = save_chunks_to_chroma(
            book_id=book_id,
            chunk_ids=chroma_chunk_ids,
            texts=texts,
            chapter_ids=chapter_ids,
            page_numbers=page_numbers,
            positions=positions
        )

        print(
            f"[BACKGROUND] 5/5: ChromaDB завершена. "
            f"Векторов: {vector_count}. "
            f"Время: {time.perf_counter() - stage_start:.2f} сек.",
            flush=True
        )

        # Обновляем статус книги.
        book.processing_status = "completed"
        db.commit()

        logger.info(
            "Обработка книги %s завершена. "
            "Страниц: %s, чанков: %s, векторов: %s",
            book_id,
            pdf_document.page_count,
            len(chunk_models),
            vector_count
        )

    except Exception:
        db.rollback()

        # Удаляем векторы, если они успели сохраниться.
        if chroma_chunk_ids:
            try:
                delete_chunks_from_chroma(chroma_chunk_ids)
            except Exception:
                logger.exception(
                    "Не удалось удалить векторы книги %s",
                    book_id
                )

        # Сохраняем статус ошибки.
        try:
            failed_book = BookRepository.get_by_id(db, book_id)

            if failed_book:
                failed_book.processing_status = "failed"
                db.commit()

        except Exception:
            db.rollback()

            logger.exception(
                "Не удалось обновить статус книги %s",
                book_id
            )

        logger.exception(
            "Ошибка при обработке книги %s",
            book_id
        )

    finally:
        db.close()
#sk-crZRFYImJzHIbFPilinUkdEZGQjV4aB7