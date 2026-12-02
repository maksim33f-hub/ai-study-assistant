from sqlalchemy.orm import Session

from app.models.chunk import DocumentChunk


class ChunkRepository:

    @staticmethod
    def create_many(db: Session, chunks: list[DocumentChunk]):
        db.add_all(chunks)
        db.flush()
        return chunks

    @staticmethod
    def get_by_book(db: Session, book_id: str):
        return db.query(DocumentChunk).filter(
            DocumentChunk.book_id == book_id
        ).order_by(
            DocumentChunk.position
        ).all()

    @staticmethod
    def get_by_chapter_ids(
        db: Session,
        book_id: str,
        chapter_ids: list[str]
    ) -> list[DocumentChunk]:

        if not chapter_ids:
            return []

        return db.query(DocumentChunk).filter(
            DocumentChunk.book_id == book_id,
            DocumentChunk.chapter_id.in_(chapter_ids)
        ).order_by(
            DocumentChunk.position,
            DocumentChunk.page_start,
            DocumentChunk.id
        ).all()