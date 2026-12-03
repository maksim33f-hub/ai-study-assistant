import logging
from pathlib import Path
import uuid

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.chapter import Chapter
from app.repositories.book_repository import BookRepository
from app.repositories.chapter_repository import ChapterRepository
from app.repositories.chunk_repository import ChunkRepository
from app.schemas.chapter import ManualChapterInput
from app.services.book_lifecycle import get_book_operation_lock
from app.vector_store.collections import (
    delete_book_from_chroma,
    save_chunks_to_chroma,
)


logger = logging.getLogger(__name__)


class BookBusyError(RuntimeError):
    """Книга прямо сейчас обрабатывается фоновой задачей."""


class BookDeletionError(RuntimeError):
    """Не удалось безопасно удалить книгу из хранилищ."""


def get_book_chapters(db: Session, book_id: str):
    book = BookRepository.get_by_id(db, book_id)

    if not book:
        raise LookupError("Книга не найдена")

    return ChapterRepository.get_by_book(db, book_id)


def get_book_chapter_tree(db: Session, book_id: str) -> list[dict]:
    book = BookRepository.get_by_id(db, book_id)

    if not book:
        raise LookupError("Книга не найдена")

    return ChapterRepository.get_tree(db, book_id)


def set_manual_chapters(
    db: Session,
    book_id: str,
    chapters: list[ManualChapterInput]
):
    book = BookRepository.get_by_id(db, book_id)

    if not book:
        raise LookupError("Книга не найдена")

    if not chapters:
        raise ValueError("Необходимо указать хотя бы одну главу")

    for chapter in chapters:
        if chapter.end_page > book.page_count:
            raise ValueError(
                f"Страница {chapter.end_page} выходит "
                f"за пределы книги ({book.page_count} страниц)"
            )

    try:
        # Удаляем прежнюю структуру книги.
        db.query(Chapter).filter(
            Chapter.book_id == book_id
        ).delete(synchronize_session=False)
        db.flush()

        # Создаём новую структуру.
        chapter_models = []
        hierarchy_stack = []

        for sort_order, item in enumerate(chapters):
            while hierarchy_stack and hierarchy_stack[-1].level >= item.level:
                hierarchy_stack.pop()

            parent = hierarchy_stack[-1] if hierarchy_stack else None

            chapter = Chapter(
                id=str(uuid.uuid4()),
                book_id=book_id,
                title=item.title.strip(),
                level=item.level,
                start_page=item.start_page,
                end_page=item.end_page,
                source="manual",
                sort_order=sort_order,
                parent=parent,
            )

            chapter_models.append(chapter)
            hierarchy_stack.append(chapter)

        ChapterRepository.create_many(db, chapter_models)

        chunks = ChunkRepository.get_by_book(db, book_id)
        for chunk in chunks:
            matches = [
                chapter
                for chapter in chapter_models
                if chapter.start_page <= chunk.page_start <= chapter.end_page
            ]

            chunk.chapter_id = (
                max(matches, key=lambda item: item.level).id
                if matches
                else None
            )

        book.structure_source = "manual"
        db.commit()
        return chapter_models

    except Exception:
        db.rollback()
        raise


def _restore_book_vectors(book_id: str, chunks: list[dict]) -> None:
    """Восстанавливает embeddings, если удаление SQLite не удалось."""
    if not chunks:
        return

    save_chunks_to_chroma(
        book_id=book_id,
        chunk_ids=[item["id"] for item in chunks],
        texts=[item["text"] for item in chunks],
        chapter_ids=[item["chapter_id"] for item in chunks],
        page_numbers=[item["page_start"] for item in chunks],
        positions=[item["position"] for item in chunks],
    )


def _delete_pdf_file(file_path: str | None) -> bool:
    """Удаляет только PDF, расположенный внутри настроенной папки книг."""
    if not file_path:
        return True

    books_root = settings.BOOKS_DIR.resolve()
    target_path = Path(file_path).resolve()

    try:
        target_path.relative_to(books_root)
    except ValueError:
        logger.warning(
            "Файл книги находится за пределами BOOKS_DIR и не будет удалён: %s",
            target_path
        )
        return False

    target_path.unlink(missing_ok=True)
    return True


def delete_book(db: Session, book_id: str) -> dict:
    """Удаляет книгу из ChromaDB, SQLite и папки PDF.

    Lock не позволяет удалить книгу одновременно с process_book в рамках
    одного процесса приложения. Если удаление в SQLite не удаётся, функция
    пытается восстановить векторы из сохранённых в SQLite чанков.
    """
    normalized_id = str(book_id).strip()
    if not normalized_id:
        raise ValueError("Необходимо указать book_id")

    operation_lock = get_book_operation_lock(normalized_id)
    if not operation_lock.acquire(blocking=False):
        raise BookBusyError(
            "Книга сейчас обрабатывается. Дождитесь завершения обработки и повторите удаление."
        )

    try:
        book = BookRepository.get_by_id(db, normalized_id)
        if not book:
            raise LookupError("Книга не найдена")

        # Состояние processing при свободном lock означает, что задача могла
        # выполняться в другом процессе или остался незавершённый статус.
        if book.processing_status == "processing":
            raise BookBusyError(
                "У книги статус processing. Убедитесь, что её фоновая обработка завершилась, "
                "затем повторите удаление."
            )

        pdf_path = book.file_path
        db_chunks = ChunkRepository.get_by_book(db, normalized_id)
        chunk_snapshot = [
            {
                "id": chunk.id,
                "text": chunk.text,
                "chapter_id": chunk.chapter_id,
                "page_start": chunk.page_start,
                "position": chunk.position,
            }
            for chunk in db_chunks
        ]

        # Удаляем по book_id, а не только по ID чанков из SQLite:
        # это также очищает возможные orphan-векторы.
        try:
            delete_book_from_chroma(normalized_id)
        except Exception as error:
            logger.exception(
                "Не удалось удалить embeddings книги %s из ChromaDB",
                normalized_id
            )
            raise BookDeletionError(
                "Не удалось удалить embeddings из ChromaDB. Запись книги и PDF сохранены."
            ) from error

        try:
            BookRepository.delete(db, book)
            db.commit()
        except Exception as error:
            db.rollback()
            try:
                _restore_book_vectors(normalized_id, chunk_snapshot)
            except Exception:
                logger.exception(
                    "Не удалось восстановить embeddings книги %s после ошибки SQLite",
                    normalized_id
                )
                raise BookDeletionError(
                    "Удаление из SQLite не удалось, и восстановить embeddings автоматически тоже не удалось. "
                    "Потребуется переиндексация книги."
                ) from error

            raise BookDeletionError(
                "Не удалось удалить книгу из SQLite. Исходная запись сохранена, embeddings восстановлены."
            ) from error

        try:
            file_deleted = _delete_pdf_file(pdf_path)
        except OSError:
            logger.exception(
                "Запись книги %s и embeddings удалены, но PDF-файл удалить не удалось",
                normalized_id
            )
            file_deleted = False

        warning = None if file_deleted else (
            "Запись книги и embeddings удалены, но PDF-файл не удалось удалить. "
            "Проверьте права доступа к папке data/books."
        )

        return {
            "id": normalized_id,
            "deleted": True,
            "file_deleted": file_deleted,
            "warning": warning,
        }

    finally:
        operation_lock.release()
