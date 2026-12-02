from sqlalchemy import String, Integer, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class Chapter(Base):
    """Узел иерархической структуры книги.

    В таблице хранятся части, главы, темы и подразделы. Тип узла
    определяется уровнем и наличием родительской записи.
    """

    __tablename__ = "chapters"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)

    book_id: Mapped[str] = mapped_column(
        ForeignKey("books.id", ondelete="CASCADE")
    )

    parent_id: Mapped[str | None] = mapped_column(
        ForeignKey("chapters.id", ondelete="CASCADE"),
        nullable=True,
        index=True
    )

    title: Mapped[str] = mapped_column(String(500))
    level: Mapped[int] = mapped_column(Integer, default=1)
    start_page: Mapped[int] = mapped_column(Integer)
    end_page: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(50))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    book = relationship("Book", back_populates="chapters")

    parent: Mapped["Chapter | None"] = relationship(
        "Chapter",
        remote_side="Chapter.id",
        back_populates="children"
    )

    children: Mapped[list["Chapter"]] = relationship(
        "Chapter",
        back_populates="parent",
        order_by="Chapter.sort_order"
    )

    chunks = relationship(
        "DocumentChunk",
        back_populates="chapter"
    )
