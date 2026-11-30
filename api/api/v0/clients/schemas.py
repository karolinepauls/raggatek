from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import MISSING, BaseModel, EmailStr, Field


class ClientBase(BaseModel):
    first_name: str = Field(min_length=1, max_length=255)
    last_name: str = Field(min_length=1, max_length=255)
    email: EmailStr
    description: str | None = Field(default=None, max_length=4000)
    social_links: list[str] | None = Field(default=None, max_length=50)


class ClientCreate(ClientBase):
    pass


class ClientUpdate(BaseModel):
    first_name: str | MISSING = Field(default=MISSING, min_length=1, max_length=255)
    last_name: str | MISSING = Field(default=MISSING, min_length=1, max_length=255)
    email: EmailStr | MISSING = Field(default=MISSING)
    description: str | MISSING = Field(default=MISSING, max_length=4000)
    social_links: list[str] | MISSING = Field(default=MISSING, max_length=50)


class ClientResponse(ClientBase):
    id: UUID
    created_at: datetime
    updated_at: datetime | None = None

    model_config = {"from_attributes": True}


class ClientListResponse(BaseModel):
    items: list[ClientResponse]
    next: str | None = None
