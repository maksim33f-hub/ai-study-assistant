from sqlalchemy import String, Integer, Text, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)

    book_id: Mapped[str] = mapped_column(
        ForeignKey("books.id", ondelete="CASCADE")
    )

    chapter_id: Mapped[str | None] = mapped_column(
        ForeignKey("chapters.id", ondelete="SET NULL"),
        nullable=True
    )

    text: Mapped[str] = mapped_column(Text)

    page_start: Mapped[int] = mapped_column(Integer)
    page_end: Mapped[int] = mapped_column(Integer)

    position: Mapped[int] = mapped_column(Integer)

    book = relationship("Book", back_populates="chunks")
    chapter = relationship("Chapter", back_populates="chunks")
