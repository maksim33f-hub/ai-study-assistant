import logging

from fastapi import (
    APIRouter,
    UploadFile,
    File,
    Depends,
    HTTPException,
    BackgroundTasks,
)
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.schemas.book import (
    BookResponse,
    BookUploadResponse,
    BookDeleteResponse,
)
from app.repositories.book_repository import BookRepository
from app.services.ingestion_service import ingest_pdf, process_book
from app.services.library_service import (
    delete_book,
    BookBusyError,
    BookDeletionError,
)


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/books",
    tags=["Books"]
)


@router.post(
    "/upload",
    response_model=BookUploadResponse,
    status_code=202
)
async def upload_book(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db)
):
    try:
        # Сохраняем PDF и создаём запись со статусом pending.
        result = await ingest_pdf(file, db)

        # Передаём дальнейшую обработку фоновой задаче.
        background_tasks.add_task(process_book, result["id"])
        return result

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        ) from error


@router.get("/", response_model=list[BookResponse])
def get_books(db: Session = Depends(get_db)):
    """Возвращает все книги, включая pending/processing/failed."""
    return BookRepository.get_all(db)


@router.get("/{book_id}", response_model=BookResponse)
def get_book(
    book_id: str,
    db: Session = Depends(get_db)
):
    book = BookRepository.get_by_id(db, book_id)

    if not book:
        raise HTTPException(
            status_code=404,
            detail="Книга не найдена"
        )

    return book


@router.delete("/{book_id}", response_model=BookDeleteResponse)
def remove_book(
    book_id: str,
    db: Session = Depends(get_db)
):
    """Удаляет книгу, её embeddings и исходный PDF."""
    try:
        return delete_book(db, book_id)

    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error

    except BookBusyError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    except BookDeletionError as error:
        logger.error("Ошибка удаления книги %s: %s", book_id, error)
        raise HTTPException(status_code=500, detail=str(error)) from error

    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
