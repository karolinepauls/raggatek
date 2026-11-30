from __future__ import annotations

from uuid import uuid4

import respx

from api import config
from api.clients.qdrant import (
    delete_document_points,
    ensure_collection,
    upsert_document_chunks,
)


async def test_ensure_collection_creates_when_missing(httpx2_mock: respx.Router) -> None:
    httpx2_mock.get(f"{config.qdrant_url()}/collections/{config.QDRANT_COLLECTION}").respond(404)
    httpx2_mock.put(f"{config.qdrant_url()}/collections/{config.QDRANT_COLLECTION}").respond(
        200,
        json={"result": True, "status": "ok"},
    )

    await ensure_collection()


async def test_ensure_collection_noop_when_exists(httpx2_mock: respx.Router) -> None:
    httpx2_mock.get(f"{config.qdrant_url()}/collections/{config.QDRANT_COLLECTION}").respond(
        200,
        json={"result": {"status": "green"}},
    )

    await ensure_collection()


async def test_upsert_document_chunks(httpx2_mock: respx.Router) -> None:
    doc_id = uuid4()
    client_id = uuid4()

    route = httpx2_mock.put(f"{config.qdrant_url()}/collections/{config.QDRANT_COLLECTION}/points").respond(
        200,
        json={"result": {"operation_id": 1, "status": "completed"}},
    )

    await upsert_document_chunks(
        document_id=doc_id,
        client_id=client_id,
        title="Sample Doc",
        chunks=["Title: Sample Doc\n\nChunk 1", "Title: Sample Doc\n\nChunk 2"],
        vectors=[[0.1] * 1024, [0.2] * 1024],
    )
    assert route.called


async def test_delete_document_points(httpx2_mock: respx.Router) -> None:
    doc_id = uuid4()

    route = httpx2_mock.post(
        f"{config.qdrant_url()}/collections/{config.QDRANT_COLLECTION}/points/delete"
    ).respond(
        200,
        json={"result": {"operation_id": 2, "status": "completed"}},
    )

    await delete_document_points(doc_id)
    assert route.called
