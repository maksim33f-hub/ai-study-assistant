import uuid

from sqlalchemy.orm import Session

from app.models.chapter import Chapter

from app.repositories.book_repository import BookRepository
from app.repositories.chapter_repository import ChapterRepository
from app.repositories.chunk_repository import ChunkRepository

from app.schemas.chapter import ManualChapterInput


def get_book_chapters(db: Session, book_id: str):
    book = BookRepository.get_by_id(db, book_id)

    if not book:
        raise LookupError("Книга не найдена")

    return ChapterRepository.get_by_book(db, book_id)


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
        # Удаляем прежнюю структуру книги
        db.query(Chapter).filter(
            Chapter.book_id == book_id
        ).delete(synchronize_session=False)

        db.flush()

        # Создаём новую структуру
        chapter_models = [
            Chapter(
                id=str(uuid.uuid4()),
                book_id=book_id,
                title=item.title,
                level=item.level,
                start_page=item.start_page,
                end_page=item.end_page,
                source="manual"
            )
            for item in chapters
        ]

        ChapterRepository.create_many(db, chapter_models)

        chunks = ChunkRepository.get_by_book(db, book_id)

        for chunk in chunks:
            matches = [
                chapter
                for chapter in chapter_models
                if chapter.start_page <= chunk.page_start
                <= chapter.end_page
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
