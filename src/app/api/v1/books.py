from fastapi import (
    APIRouter,
    UploadFile,
    File,
    Depends,
    HTTPException,
    BackgroundTasks
)
from sqlalchemy.orm import Session

from app.api.dependencies import get_db
from app.schemas.book import BookResponse, BookUploadResponse
from app.repositories.book_repository import BookRepository
from app.services.ingestion_service import ingest_pdf, process_book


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
        background_tasks.add_task(
            process_book,
            result["id"]
        )

        return result

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        )


@router.get("/", response_model=list[BookResponse])
def get_books(db: Session = Depends(get_db)):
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