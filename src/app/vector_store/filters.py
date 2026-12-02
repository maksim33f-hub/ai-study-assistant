from typing import Any, Literal


SearchMode = Literal["book", "chapters"]


def build_search_filter(
    book_id: str,
    mode: SearchMode,
    chapter_ids: list[str] | None = None
) -> dict[str, Any]:
    """
    Создаёт фильтр ChromaDB для поиска по книге или выбранным главам.
    """

    book_id = str(book_id).strip()

    if not book_id:
        raise ValueError("Необходимо указать book_id")

    # Режим поиска по всей книге.
    if mode == "book":

        if chapter_ids:
            raise ValueError(
                "Для поиска по всей книге не нужно передавать chapter_ids"
            )

        return {
            "book_id": book_id
        }

    # Режим поиска по выбранным главам.
    if mode == "chapters":

        if not chapter_ids:
            raise ValueError(
                "Необходимо выбрать хотя бы одну главу"
            )

        normalized_ids = []

        for chapter_id in chapter_ids:
            chapter_id = str(chapter_id).strip()

            if not chapter_id:
                raise ValueError("Обнаружен пустой chapter_id")

            if chapter_id not in normalized_ids:
                normalized_ids.append(chapter_id)

        return {
            "$and": [
                {"book_id": book_id},
                {"chapter_id": {"$in": normalized_ids}}
            ]
        }

    raise ValueError(f"Неизвестный режим поиска: {mode}")