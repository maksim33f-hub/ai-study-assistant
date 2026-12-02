import logging

from fastapi import (
    APIRouter,
    Depends,
    HTTPException
)

from sqlalchemy.orm import Session

from app.api.dependencies import get_db

from app.schemas.summary import (
    SummaryRequest,
    SummaryGenerationResponse,
    SummaryItemResponse
)

from app.repositories.book_repository import BookRepository
from app.repositories.summary_repository import SummaryRepository

from app.services.summary_service import generate_summaries

from app.llm.base import LLMProviderError


logger = logging.getLogger(__name__)


router = APIRouter(
    prefix="/summaries",
    tags=["Summaries"]
)


# --------------------------------------------------
# 1. Генерация саммари
# --------------------------------------------------

@router.post(
    "/generate",
    response_model=SummaryGenerationResponse
)
def create_summaries(
    request: SummaryRequest,
    db: Session = Depends(get_db)
):

    try:

        mode, summaries = generate_summaries(
            db=db,
            request=request
        )

        return SummaryGenerationResponse(
            book_id=request.book_id,
            mode=mode,
            total=len(summaries),
            summaries=summaries
        )

    except LookupError as error:

        raise HTTPException(
            status_code=404,
            detail=str(error)
        ) from error

    except ValueError as error:

        raise HTTPException(
            status_code=422,
            detail=str(error)
        ) from error

    except LLMProviderError as error:

        logger.exception(
            "Ошибка LLM при генерации саммари"
        )

        raise HTTPException(
            status_code=502,
            detail="Не удалось получить ответ от LLM-провайдера"
        ) from error

    except Exception as error:

        logger.exception(
            "Необработанная ошибка при создании саммари"
        )

        raise HTTPException(
            status_code=500,
            detail="Не удалось создать саммари"
        ) from error


# --------------------------------------------------
# 2. Получение всех саммари книги
# --------------------------------------------------

@router.get(
    "/books/{book_id}",
    response_model=list[SummaryItemResponse]
)
def get_book_summaries(
    book_id: str,
    db: Session = Depends(get_db)
):

    book = BookRepository.get_by_id(
        db,
        book_id
    )

    if not book:

        raise HTTPException(
            status_code=404,
            detail="Книга не найдена"
        )

    return SummaryRepository.get_by_book(
        db,
        book_id
    )


# --------------------------------------------------
# 3. Получение одного саммари
# --------------------------------------------------

@router.get(
    "/{summary_id}",
    response_model=SummaryItemResponse
)
def get_summary(
    summary_id: str,
    db: Session = Depends(get_db)
):

    summary = SummaryRepository.get_by_id(
        db,
        summary_id
    )

    if not summary:

        raise HTTPException(
            status_code=404,
            detail="Саммари не найдено"
        )

    return summary