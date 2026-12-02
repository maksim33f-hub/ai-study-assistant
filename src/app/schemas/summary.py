from datetime import datetime
from typing import Literal

from pydantic import (
    BaseModel,
    Field,
    ConfigDict,
    field_validator,
    model_validator
)


class SummaryRequest(BaseModel):

    book_id: str = Field(min_length=1)

    chapter_ids: list[str] | None = None

    query: str | None = Field(
        default=None,
        max_length=5000
    )

    top_k: int = Field(
        default=5,
        ge=1,
        le=50
    )

    @field_validator("book_id")
    @classmethod
    def validate_book_id(cls, value: str) -> str:

        value = value.strip()

        if not value:
            raise ValueError("Необходимо указать book_id")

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

    @field_validator("query")
    @classmethod
    def validate_query(
        cls,
        value: str | None
    ) -> str | None:

        if value is None:
            return None

        value = value.strip()

        if not value:
            raise ValueError(
                "Текстовый запрос не может быть пустым"
            )

        return value

    @model_validator(mode="after")
    def validate_request_mode(self):

        has_chapters = bool(self.chapter_ids)
        has_query = self.query is not None

        if has_chapters == has_query:
            raise ValueError(
                "Необходимо либо выбрать главы, либо указать "
                "текстовый запрос. Одновременно использовать "
                "оба режима нельзя."
            )

        return self


class SummaryItemResponse(BaseModel):

    id: str
    book_id: str
    chapter_id: str | None

    title: str
    content: str

    source_type: Literal["chapter", "query"]

    query: str | None
    model_name: str | None

    chunk_count: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SummaryGenerationResponse(BaseModel):

    book_id: str

    mode: Literal["chapters", "query"]

    total: int

    summaries: list[SummaryItemResponse]