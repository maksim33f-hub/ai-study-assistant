import logging

from fastapi import APIRouter, HTTPException

from app.llm.base import LLMProviderError as BaseLLMProviderError
from app.llm.chat_client import LLMProviderError as ChatLLMProviderError
from app.schemas.chat import ChatRequest, ChatResponse, ChatSourceDetail
from app.services.chat_service import answer_question, get_source_detail

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/chat", tags=["Chat"])


@router.get("/")
def chat_status():
    return {"message": "Chat router is working", "endpoint": "POST /api/v1/chat/"}


@router.post("/", response_model=ChatResponse)
def ask_question(request: ChatRequest):
    try:
        return answer_question(request)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except (BaseLLMProviderError, ChatLLMProviderError) as error:
        logger.exception("LLM недоступна при обработке вопроса RAG-чата")
        raise HTTPException(
            status_code=503,
            detail="Модель сейчас недоступна. Проверьте подключение к LLM API и настройки LLM_API_KEY.",
        ) from error
    except Exception as error:
        logger.exception("Ошибка при обработке вопроса RAG-чата")
        raise HTTPException(status_code=500, detail="Не удалось обработать вопрос к книге") from error


@router.get("/sources/{chunk_id}", response_model=ChatSourceDetail)
def read_chat_source(chunk_id: str):
    try:
        return get_source_detail(chunk_id)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except Exception as error:
        logger.exception("Не удалось получить источник %s", chunk_id)
        raise HTTPException(status_code=500, detail="Не удалось получить текст источника") from error
