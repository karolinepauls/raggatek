"""Keyset pagination utilities and query helpers."""

from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from pydantic import ValidationError
from sqlalchemy import and_, or_

from api.schemas import Cursor


def encode_cursor(created_at: datetime, pub_id: UUID) -> str:
    """Encode a (created_at, pub_id) pair into a URL-safe base64 string."""
    cursor = Cursor(created_at=created_at, pub_id=pub_id)
    payload = json.dumps(cursor.model_dump(mode="json"))
    return base64.urlsafe_b64encode(payload.encode()).decode()


def decode_cursor(cursor: str | None) -> Cursor | None:
    """Decode and validate a URL-safe base64 cursor string into a ``Cursor``."""
    if cursor is None:
        return None
    try:
        payload = base64.urlsafe_b64decode(cursor.encode()).decode()
        data = json.loads(payload)
        return Cursor.model_validate(data)
    except (binascii.Error, UnicodeDecodeError, json.JSONDecodeError, ValidationError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid cursor",
        ) from exc


def keyset_filter(
    created_at_col: Any,
    pub_id_col: Any,
    cursor: Cursor,
) -> Any:
    """Build a keyset WHERE (created_at, pub_id) <= (cursor.created_at, cursor.pub_id) clause."""
    return or_(
        created_at_col < cursor.created_at,
        and_(
            created_at_col == cursor.created_at,
            pub_id_col <= cursor.pub_id,
        ),
    )


def paginate[T](
    rows: Sequence[T],
    limit: int,
) -> tuple[list[T], str | None]:
    """Slice N+1 lookahead rows to limit and return the next page cursor if present."""
    has_next = len(rows) > limit
    items = list(rows[:limit])
    next_token = None
    if has_next:
        next_item = rows[limit]
        next_token = encode_cursor(getattr(next_item, "created_at"), getattr(next_item, "pub_id"))
    return items, next_token
