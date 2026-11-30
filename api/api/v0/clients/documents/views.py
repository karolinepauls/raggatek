from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path, Query, status
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from api.clients.qdrant import delete_document_points
from api.db import AsyncSession, get_async_session
from api.models import Client, Document
from api.pagination import decode_cursor, keyset_filter, paginate
from api.v0.clients.documents.schemas import (
    DocumentCreate,
    DocumentListResponse,
    DocumentResponse,
    DocumentUpdate,
)
from api.workflows.ingest import ingest_document

router = APIRouter()

MAX_LIMIT = 100


@router.post(
    "/clients/{client_id}/documents",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_document(
    client_id: Annotated[UUID, Path()],
    doc_in: DocumentCreate,
    session: Annotated[AsyncSession, Depends(get_async_session)],
    background_tasks: BackgroundTasks,
) -> DocumentResponse:
    result = await session.execute(select(Client).where(Client.pub_id == client_id))
    client = result.scalar_one_or_none()
    if client is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")

    document = Document(client_id=client.priv_id, **doc_in.model_dump())
    session.add(document)
    await session.commit()
    await session.refresh(document)

    background_tasks.add_task(ingest_document, document.pub_id)
    return DocumentResponse.model_validate(document)


@router.get("/clients/{client_id}/documents", response_model=DocumentListResponse)
async def list_documents(
    client_id: Annotated[UUID, Path()],
    session: Annotated[AsyncSession, Depends(get_async_session)],
    next_token: str | None = Query(default=None, alias="next"),
    limit: int = Query(default=MAX_LIMIT, le=MAX_LIMIT, ge=1),
) -> DocumentListResponse:
    result = await session.execute(select(Client).where(Client.pub_id == client_id))
    client = result.scalar_one_or_none()
    if client is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")

    cursor = decode_cursor(next_token)

    query = (
        select(Document)
        .where(Document.client_id == client.priv_id)
        .options(joinedload(Document.client))
        .order_by(Document.created_at.desc(), Document.pub_id.desc())
    )
    if cursor:
        query = query.where(
            keyset_filter(
                Document.created_at,
                Document.pub_id,
                cursor,
            )
        )

    query = query.limit(limit + 1)
    result = await session.execute(query)
    rows = result.scalars().all()

    items, next_cursor = paginate(rows, limit)

    return DocumentListResponse(
        items=[DocumentResponse.model_validate(row) for row in items],
        next=next_cursor,
    )


@router.put(
    "/clients/{client_id}/documents/{doc_id}",
    response_model=DocumentResponse,
)
async def update_document(
    client_id: Annotated[UUID, Path()],
    doc_id: Annotated[UUID, Path()],
    doc_in: DocumentUpdate,
    session: Annotated[AsyncSession, Depends(get_async_session)],
    background_tasks: BackgroundTasks,
) -> DocumentResponse:
    client_result = await session.execute(select(Client).where(Client.pub_id == client_id))
    client = client_result.scalar_one_or_none()
    if client is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")

    doc_result = await session.execute(
        select(Document)
        .where(Document.pub_id == doc_id, Document.client_id == client.priv_id)
        .options(joinedload(Document.client))
    )
    document = doc_result.scalar_one_or_none()
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    data = doc_in.model_dump(exclude_unset=True)
    content_changed = "title" in data or "content" in data
    for field, value in data.items():
        setattr(document, field, value)
    document.updated_at = datetime.now(UTC)
    if content_changed:
        document.state = "pending"
        document.summary = None

    await session.commit()
    await session.refresh(document)

    if content_changed:
        background_tasks.add_task(ingest_document, document.pub_id)

    return DocumentResponse.model_validate(document)


@router.delete(
    "/clients/{client_id}/documents/{doc_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_document(
    client_id: Annotated[UUID, Path()],
    doc_id: Annotated[UUID, Path()],
    session: Annotated[AsyncSession, Depends(get_async_session)],
    background_tasks: BackgroundTasks,
) -> None:
    client_result = await session.execute(select(Client).where(Client.pub_id == client_id))
    client = client_result.scalar_one_or_none()
    if client is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Client not found")

    doc_result = await session.execute(
        select(Document).where(Document.pub_id == doc_id).where(Document.client_id == client.priv_id)
    )
    document = doc_result.scalar_one_or_none()
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    await session.delete(document)
    await session.commit()
    background_tasks.add_task(delete_document_points, doc_id)
