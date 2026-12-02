import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from sqlalchemy import inspect, text

from app.database.connection import engine


def migrate():
    inspector = inspect(engine)

    if "books" not in inspector.get_table_names():
        raise RuntimeError("Таблица books ещё не создана")

    columns = [
        column["name"]
        for column in inspector.get_columns("books")
    ]

    if "processing_status" not in columns:
        with engine.begin() as connection:
            connection.execute(
                text(
                    """
                    ALTER TABLE books
                    ADD COLUMN processing_status
                    VARCHAR(20) NOT NULL DEFAULT 'uploaded'
                    """
                )
            )

        print("Поле processing_status успешно добавлено")
    else:
        print("Поле processing_status уже существует")


if __name__ == "__main__":
    migrate()