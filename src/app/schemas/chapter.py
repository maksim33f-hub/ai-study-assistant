from pydantic import BaseModel, ConfigDict, Field, model_validator


class ChapterResponse(BaseModel):
    id: str
    title: str
    level: int
    start_page: int
    end_page: int
    source: str

    model_config = ConfigDict(from_attributes=True)


class ChapterTreeResponse(BaseModel):
    id: str
    parent_id: str | None = None
    title: str
    level: int
    start_page: int
    end_page: int
    source: str
    sort_order: int
    children: list["ChapterTreeResponse"] = Field(default_factory=list)


class ManualChapterInput(BaseModel):
    title: str = Field(min_length=1, max_length=500)
    level: int = Field(default=1, ge=1, le=6)
    start_page: int = Field(ge=1)
    end_page: int = Field(ge=1)

    @model_validator(mode="after")
    def validate_pages(self):
        if self.end_page < self.start_page:
            raise ValueError(
                "end_page не может быть меньше start_page"
            )
        return self
