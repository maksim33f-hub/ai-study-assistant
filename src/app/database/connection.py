from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.models.summary import Summary
from app.core.config import settings
from app.database.base import Base


engine = create_engine(
    settings.DATABASE_URL,
    connect_args={
        "check_same_thread": False,
        "timeout": 30
    }
)


SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine
)


def init_db():
    from app.models.book import Book
    from app.models.chapter import Chapter
    from app.models.chunk import DocumentChunk
    from app.models.summary import Summary

    settings.DATABASE_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    # Включаем режим WAL для SQLite.
    with engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA journal_mode=WAL")
        connection.commit()

    # Создаём таблицы.
    Base.metadata.create_all(bind=engine)