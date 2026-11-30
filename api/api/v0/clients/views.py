from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from api.db import AsyncSession, get_async_session
from api.models import Client
from api.pagination import decode_cursor, keyset_filter, paginate
from api.v0.clients.schemas import (
    ClientCreate,
    ClientListResponse,
    ClientResponse,
    ClientUpdate,
)

router = APIRouter()

MAX_LIMIT = 100


@router.post(
    "/clients",
    response_model=ClientResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_client(
    client_in: ClientCreate,
    session: Annotated[AsyncSession, Depends(get_async_session)],
) -> ClientResponse:
    client = Client(**client_in.model_dump())
    session.add(client)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Client with this email already exists",
        ) from exc

    await session.refresh(client)
    return ClientResponse.model_validate(client)


@router.get("/clients", response_model=ClientListResponse)
async def list_clients(
    session: Annotated[AsyncSession, Depends(get_async_session)],
    next_token: str | None = Query(default=None, alias="next"),
    limit: int = Query(default=MAX_LIMIT, le=MAX_LIMIT, ge=1),
) -> ClientListResponse:
    cursor = decode_cursor(next_token)

    query = select(Client).order_by(Client.created_at.desc(), Client.pub_id.desc())
    if cursor:
        query = query.where(
            keyset_filter(
                Client.created_at,
                Client.pub_id,
                cursor,
            )
        )

    query = query.limit(limit + 1)
    result = await session.execute(query)
    rows = result.scalars().all()

    items, next_cursor = paginate(rows, limit)

    return ClientListResponse(
        items=[ClientResponse.model_validate(row) for row in items],
        next=next_cursor,
    )


@router.get("/clients/{id}", response_model=ClientResponse)
async def get_client(
    id: Annotated[UUID, Path()],
    session: Annotated[AsyncSession, Depends(get_async_session)],
) -> ClientResponse:
    result = await session.execute(select(Client).where(Client.pub_id == id))
    client = result.scalar_one_or_none()
    if client is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")
    return ClientResponse.model_validate(client)


@router.put("/clients/{id}", response_model=ClientResponse)
async def update_client(
    id: Annotated[UUID, Path()],
    client_in: ClientUpdate,
    session: Annotated[AsyncSession, Depends(get_async_session)],
) -> ClientResponse:
    result = await session.execute(select(Client).where(Client.pub_id == id))
    client = result.scalar_one_or_none()
    if client is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")

    data = client_in.model_dump(exclude_unset=True)
    for field, value in data.items():
        setattr(client, field, value)
    client.updated_at = datetime.now(UTC)

    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Client with this email already exists",
        ) from exc

    await session.refresh(client)
    return ClientResponse.model_validate(client)


@router.delete("/clients/{id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_client(
    id: Annotated[UUID, Path()],
    session: Annotated[AsyncSession, Depends(get_async_session)],
) -> None:
    result = await session.execute(select(Client).where(Client.pub_id == id))
    client = result.scalar_one_or_none()
    if client is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")
    await session.delete(client)
    await session.commit()
