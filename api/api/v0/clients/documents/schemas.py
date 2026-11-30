from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import MISSING, BaseModel, Field


class DocumentBase(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    content: str = Field(min_length=1)


class DocumentCreate(DocumentBase):
    pass


class DocumentUpdate(BaseModel):
    title: str | MISSING = Field(default=MISSING, min_length=1, max_length=255)
    content: str | MISSING = Field(default=MISSING, min_length=1)


class DocumentResponse(DocumentBase):
    id: UUID
    client_id: UUID = Field(alias="client_public_id")
    state: str
    embedding_failure_count: int
    summary_failure_count: int
    summary: str | None = None
    created_at: datetime
    updated_at: datetime | None = None

    model_config = {"from_attributes": True}


class DocumentListResponse(BaseModel):
    items: list[DocumentResponse]
    next: str | None = None
