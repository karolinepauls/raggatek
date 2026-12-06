from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from api.db import Base

if TYPE_CHECKING:
    from api.models.client import Client


class DocumentState(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class Document(Base):
    __tablename__ = "document"

    priv_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    pub_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        unique=True,
        index=True,
        server_default=func.gen_random_uuid(),
    )
    client_id: Mapped[int] = mapped_column(
        ForeignKey("client.priv_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(nullable=False)
    content: Mapped[str] = mapped_column(nullable=False)
    state: Mapped[DocumentState] = mapped_column(String, nullable=False, default=DocumentState.PENDING)
    embedding_failure_count: Mapped[int] = mapped_column(
        nullable=False, default=0
    )  # Counts embedding job failures, not individual embedding call failures.
    summary_failure_count: Mapped[int] = mapped_column(nullable=False, default=0)
    summary: Mapped[str | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    @property
    def id(self) -> uuid.UUID:
        return self.pub_id

    @property
    def client_public_id(self) -> uuid.UUID:
        return self.client.pub_id

    client: Mapped[Client] = relationship(back_populates="documents")
