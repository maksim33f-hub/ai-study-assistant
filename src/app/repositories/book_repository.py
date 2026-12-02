from sqlalchemy.orm import Session

from app.models.book import Book


class BookRepository:

    @staticmethod
    def create(db: Session, book: Book):
        db.add(book)
        db.flush()
        return book

    @staticmethod
    def get_by_id(db: Session, book_id: str):
        return db.query(Book).filter(
            Book.id == book_id
        ).first()

    @staticmethod
    def get_all(db: Session):
        return db.query(Book).order_by(
            Book.created_at.desc()
        ).all()
