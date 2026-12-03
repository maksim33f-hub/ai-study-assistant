from datetime import datetime

from pydantic import BaseModel, ConfigDict


class BookResponse(BaseModel):
    id: str
    title: str
    original_filename: str
    page_count: int
    structure_source: str
    processing_status: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class BookUploadResponse(BaseModel):
    id: str
    title: str
    original_filename: str
    processing_status: str


class BookDeleteResponse(BaseModel):
    id: str
    deleted: bool
    file_deleted: bool
    warning: str | None = None
