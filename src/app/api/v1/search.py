import logging

from fastapi import APIRouter, HTTPException

from app.schemas.search import (
    SearchRequest,
    SearchResponse
)

from app.services.retrieval_service import search_chunks


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/search",
    tags=["Search"]
)


@router.post("/", response_model=SearchResponse)
def search_book(request: SearchRequest):
    """
    Выполняет RAG-поиск по выбранной книге или главам.
    """

    try:
        results = search_chunks(
            query=request.query,
            book_id=request.book_id,
            mode=request.mode,
            chapter_ids=request.chapter_ids,
            top_k=request.top_k
        )

        return SearchResponse(
            query=request.query,
            book_id=request.book_id,
            mode=request.mode,
            chapter_ids=request.chapter_ids,
            total=len(results),
            results=results
        )

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error)
        ) from error

    except Exception as error:
        logger.exception("Ошибка при выполнении RAG-поиска")

        raise HTTPException(
            status_code=500,
            detail="Не удалось выполнить поисковый запрос"
        ) from error