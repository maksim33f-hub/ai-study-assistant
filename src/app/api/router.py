from fastapi import APIRouter

from app.api.v1 import books
from app.api.v1 import chapters
from app.api.v1 import chat
from app.api.v1 import search
from app.api.v1 import summaries


api_router = APIRouter()

api_router.include_router(books.router)
api_router.include_router(chapters.router)
api_router.include_router(chat.router)
api_router.include_router(search.router)
api_router.include_router(summaries.router)

