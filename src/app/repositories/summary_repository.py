from sqlalchemy.orm import Session

from app.models.summary import Summary


class SummaryRepository:

    @staticmethod
    def create(db: Session, summary: Summary):
        db.add(summary)
        db.flush()
        return summary

    @staticmethod
    def get_by_id(db: Session, summary_id: str):
        return db.query(Summary).filter(
            Summary.id == summary_id
        ).first()

    @staticmethod
    def get_by_book(db: Session, book_id: str):
        return db.query(Summary).filter(
            Summary.book_id == book_id
        ).order_by(
            Summary.created_at.desc()
        ).all()

    @staticmethod
    def get_by_chapter(
        db: Session,
        book_id: str,
        chapter_id: str
    ):
        return db.query(Summary).filter(
            Summary.book_id == book_id,
            Summary.chapter_id == chapter_id
        ).order_by(
            Summary.created_at.desc()
        ).all()