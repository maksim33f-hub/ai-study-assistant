from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.schemas.chapter import (
    ChapterResponse,
    ChapterTreeResponse,
    ManualChapterInput,
)
from app.services.library_service import (
    get_book_chapters,
    get_book_chapter_tree,
    set_manual_chapters,
)


router = APIRouter(
    prefix="/chapters",
    tags=["Chapters"]
)


@router.get(
    "/books/{book_id}",
    response_model=list[ChapterResponse]
)
def get_chapters(
    book_id: str,
    db: Session = Depends(get_db)
):
    """Возвращает плоский список глав (сохранён для совместимости)."""
    try:
        return get_book_chapters(db, book_id)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get(
    "/books/{book_id}/tree",
    response_model=list[ChapterTreeResponse]
)
def get_chapter_tree(
    book_id: str,
    db: Session = Depends(get_db)
):
    """Возвращает иерархическое дерево глав и подглав книги."""
    try:
        return get_book_chapter_tree(db, book_id)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.put(
    "/books/{book_id}/manual",
    response_model=list[ChapterResponse]
)
def define_manual_chapters(
    book_id: str,
    chapters: list[ManualChapterInput],
    db: Session = Depends(get_db)
):
    try:
        return set_manual_chapters(db, book_id, chapters)

    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error

    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
