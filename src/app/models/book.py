from datetime import datetime, timezone

from sqlalchemy import String, Integer, DateTime
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class Book(Base):
    __tablename__ = "books"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)

    title: Mapped[str] = mapped_column(String(500))
    original_filename: Mapped[str] = mapped_column(String(500))
    file_path: Mapped[str] = mapped_column(String(1000))

    page_count: Mapped[int] = mapped_column(Integer)

    structure_source: Mapped[str] = mapped_column(
        String(50),
        default="manual_required"
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc)
    )

    chapters = relationship(
        "Chapter",
        back_populates="book",
        cascade="all, delete-orphan"
    )

    chunks = relationship(
        "DocumentChunk",
        back_populates="book",
        cascade="all, delete-orphan"
    )

    processing_status: Mapped[str] = mapped_column(
        String(20),
        default="uploaded",
        nullable=False
    )
