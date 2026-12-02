from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


ChatRole = Literal["user", "assistant"]
ChatMode = Literal["book", "chapters"]


class ChatHistoryMessage(BaseModel):
    """Одно предыдущее сообщение диалога."""

    role: ChatRole
    content: str = Field(min_length=1, max_length=4000)

    @field_validator("content")
    @classmethod
    def clean_content(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Сообщение истории не может быть пустым")
        return value


class ChatRequest(BaseModel):
    """Запрос к RAG-чату по выбранной книге или главам."""

    message: str = Field(min_length=1, max_length=5000)
    book_id: str = Field(min_length=1)
    mode: ChatMode = "book"
    chapter_ids: list[str] | None = None
    top_k: int = Field(default=5, ge=1, le=15)
    history: list[ChatHistoryMessage] = Field(default_factory=list, max_length=12)

    @field_validator("message", "book_id")
    @classmethod
    def validate_required_strings(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Поле не может быть пустым")
        return value

    @field_validator("chapter_ids")
    @classmethod
    def normalize_chapter_ids(
        cls,
        value: list[str] | None
    ) -> list[str] | None:
        if value is None:
            return None

        normalized = [str(item).strip() for item in value]
        if any(not item for item in normalized):
            raise ValueError("chapter_id не может быть пустым")

        return list(dict.fromkeys(normalized))

    @model_validator(mode="after")
    def validate_scope(self):
        if self.mode == "book" and self.chapter_ids:
            raise ValueError(
                "При поиске по всей книге chapter_ids передавать нельзя"
            )
        if self.mode == "chapters" and not self.chapter_ids:
            raise ValueError(
                "Для поиска по выбранным главам необходимо передать chapter_ids"
            )
        return self


class ChatSource(BaseModel):
    """Проверяемый источник, использованный при формировании ответа."""

    source_id: str
    chunk_id: str
    book_id: str
    chapter_id: str | None = None
    chapter_title: str | None = None
    page_start: int
    page_end: int
    excerpt: str
    distance: float
    url: str


class ChatResponse(BaseModel):
    query: str
    book_id: str
    mode: ChatMode
    chapter_ids: list[str] | None = None
    answer: str
    total_sources: int
    sources: list[ChatSource]


class ChatSourceDetail(BaseModel):
    """Полный текст найденного фрагмента по ссылке из ChatSource.url."""

    chunk_id: str
    book_id: str
    chapter_id: str | None = None
    chapter_title: str | None = None
    page_start: int
    page_end: int
    text: str
