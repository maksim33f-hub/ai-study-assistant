"""Однократная миграция SQLite для иерархии глав.

Запуск из корня проекта в PowerShell:
    $env:PYTHONPATH = "src"
    python scripts\\migrate_chapter_tree.py
"""

from sqlalchemy import create_engine, inspect

from app.core.config import settings


def main() -> None:
    engine = create_engine(settings.DATABASE_URL)
    inspector = inspect(engine)

    if "chapters" not in inspector.get_table_names():
        raise RuntimeError(
            "Таблица chapters не найдена. Сначала запустите приложение, "
            "чтобы создать исходную схему базы данных."
        )

    columns = {column["name"] for column in inspector.get_columns("chapters")}

    with engine.begin() as connection:
        if "parent_id" not in columns:
            connection.exec_driver_sql(
                "ALTER TABLE chapters ADD COLUMN parent_id "
                "VARCHAR(36) REFERENCES chapters(id) ON DELETE CASCADE"
            )
            print("Добавлено поле chapters.parent_id")
        else:
            print("Поле chapters.parent_id уже существует")

        if "sort_order" not in columns:
            connection.exec_driver_sql(
                "ALTER TABLE chapters ADD COLUMN sort_order INTEGER NOT NULL DEFAULT 0"
            )
            print("Добавлено поле chapters.sort_order")
        else:
            print("Поле chapters.sort_order уже существует")

        connection.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_chapters_parent_id "
            "ON chapters(parent_id)"
        )

    print("Миграция иерархии глав завершена")


if __name__ == "__main__":
    main()
