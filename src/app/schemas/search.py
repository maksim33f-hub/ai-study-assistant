from typing import Literal

from pydantic import (
    BaseModel,
    Field,
    field_validator,
    model_validator
)


class SearchRequest(BaseModel):
    """Данные для выполнения поискового запроса."""

    query: str = Field(
        min_length=1,
        max_length=5000
    )

    book_id: str = Field(
        min_length=1
    )

    mode: Literal["book", "chapters"] = "book"

    chapter_ids: list[str] | None = None

    top_k: int = Field(
        default=5,
        ge=1,
        le=50
    )

    @field_validator("query", "book_id")
    @classmethod
    def validate_required_strings(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("Поле не может быть пустым")

        return value

    @field_validator("chapter_ids")
    @classmethod
    def validate_chapter_ids(
        cls,
        value: list[str] | None
    ) -> list[str] | None:

        if value is None:
            return None

        normalized = [item.strip() for item in value]

        if any(not item for item in normalized):
            raise ValueError("chapter_id не может быть пустым")

        return list(dict.fromkeys(normalized))

    @model_validator(mode="after")
    def validate_search_mode(self):

        if self.mode == "book" and self.chapter_ids:
            raise ValueError(
                "При поиске по всей книге chapter_ids передавать нельзя"
            )

        if self.mode == "chapters" and not self.chapter_ids:
            raise ValueError(
                "Для поиска по главам необходимо выбрать главы"
            )

        return self


class SearchResultItem(BaseModel):
    """Один найденный текстовый фрагмент."""

    chunk_id: str
    text: str
    book_id: str
    chapter_id: str | None = None
    page_number: int
    distance: float
    rank: int


class SearchResponse(BaseModel):
    """Результат поискового запроса."""

    query: str
    book_id: str
    mode: Literal["book", "chapters"]
    chapter_ids: list[str] | None = None
    total: int
    results: list[SearchResultItem]