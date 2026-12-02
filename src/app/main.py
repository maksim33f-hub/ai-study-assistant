from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.config import settings
from app.api.router import api_router
from app.database.connection import init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.BOOKS_DIR.mkdir(parents=True, exist_ok=True)
    settings.DATABASE_DIR.mkdir(parents=True, exist_ok=True)
    settings.CHROMA_DIR.mkdir(parents=True, exist_ok=True)

    init_db()

    yield


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    debug=settings.DEBUG,
    description="AI assistant for studying books and technical materials",
    lifespan=lifespan
)

app.include_router(
    api_router,
    prefix=settings.API_V1_PREFIX
)


@app.get("/")
def home():
    return {
        "message": "AI Study Assistant API is running"
    }


@app.get("/health")
def health_check():
    return {
        "status": "ok"
    }
