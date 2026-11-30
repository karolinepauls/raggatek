"""Shared API schemas."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class Cursor(BaseModel):
    """Keyset pagination cursor carrying ``created_at`` and ``pub_id`` of the last item."""

    created_at: datetime
    pub_id: UUID
