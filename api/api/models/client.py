from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from api.db import Base

if TYPE_CHECKING:
    from api.models.document import Document


class Client(Base):
    __tablename__ = "client"

    priv_id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    pub_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        unique=True,
        index=True,
        server_default=func.gen_random_uuid(),
    )
    first_name: Mapped[str] = mapped_column(nullable=False)
    last_name: Mapped[str] = mapped_column(nullable=False)
    email: Mapped[str] = mapped_column(nullable=False, unique=True, index=True)
    description: Mapped[str | None] = mapped_column(nullable=True)
    social_links: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    @property
    def id(self) -> uuid.UUID:
        return self.pub_id

    documents: Mapped[list[Document]] = relationship(back_populates="client", cascade="all, delete-orphan")
