"""Qdrant vector database HTTP client.

Rationale for custom client:
- Reuses the project's standard `httpx2` library (0 added bytes vs ~100MB+ for official `qdrant-client`).
- Avoids pulling compiled C++ binary extensions (`grpcio`, `protobuf`) required by the official SDK.
- Enables 100% offline, zero-monkeypatch test interception via `pytest-httpx2` (`httpx2_mock`),
  which the official SDK bypasses because it hardcodes gRPC or standard `httpx`.
- Exposes clean module-level functions with isolated Tenacity retry schedules for our exact
  4 REST operations (`/collections`, `/points`, `/points/delete`, `/points/search`).
"""

from __future__ import annotations

import threading
import uuid
from typing import Any
from uuid import UUID

import httpx2
import logstruct

from api import config
from api.clients.retry import retry_transient

log = logstruct.getLogger(__name__)


class QdrantError(Exception):
    """Base exception for Qdrant operations."""


class QdrantNetworkError(QdrantError):
    """Network connection failure with Qdrant."""


class QdrantTimeoutError(QdrantNetworkError):
    """Timeout waiting for Qdrant."""


class QdrantAPIError(QdrantError):
    """HTTP error response from Qdrant."""


_local = threading.local()


def get_qdrant_client() -> httpx2.AsyncClient:
    """Return thread-local shared AsyncClient for Qdrant REST API."""
    client = getattr(_local, "client", None)
    if client is None or client.is_closed:
        client = httpx2.AsyncClient(
            base_url=config.qdrant_url(),
            timeout=httpx2.Timeout(20.0, connect=5.0),
        )
        _local.client = client
    return client


@retry_transient(QdrantNetworkError, QdrantTimeoutError)
async def ensure_collection(
    collection_name: str | None = None,
    vector_size: int = 1024,
) -> None:
    """Ensure the target vector collection exists in Qdrant with cosine distance."""
    name = collection_name or config.QDRANT_COLLECTION
    client = get_qdrant_client()

    try:
        resp = await client.get(f"/collections/{name}")
        if resp.status_code == 200:
            return
        if resp.status_code == 404:
            create_resp = await client.put(
                f"/collections/{name}",
                json={
                    "vectors": {
                        "size": vector_size,
                        "distance": "Cosine",
                    }
                },
            )
            if create_resp.is_error:
                if "already exists" in create_resp.text:
                    return
                raise QdrantAPIError(f"Failed to create Qdrant collection {name}: {create_resp.text}")
            log.info("Created Qdrant vector collection", collection=name, vector_size=vector_size)
            return
        raise QdrantAPIError(f"Unexpected response checking collection: {resp.status_code} {resp.text}")
    except httpx2.TimeoutException as exc:
        raise QdrantTimeoutError(f"Timeout connecting to Qdrant: {exc}") from exc
    except httpx2.NetworkError as exc:
        raise QdrantNetworkError(f"Network error connecting to Qdrant: {exc}") from exc


@retry_transient(QdrantNetworkError, QdrantTimeoutError)
async def upsert_document_chunks(
    document_id: UUID,
    client_id: UUID,
    title: str,
    chunks: list[str],
    vectors: list[list[float]],
    collection_name: str | None = None,
) -> None:
    """Upsert vectorized document chunks into Qdrant."""
    if not chunks:
        return

    name = collection_name or config.QDRANT_COLLECTION
    client = get_qdrant_client()

    points: list[dict[str, Any]] = []
    for i, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True)):
        point_id = str(uuid.uuid5(document_id, f"chunk_{i}"))
        points.append(
            {
                "id": point_id,
                "vector": vector,
                "payload": {
                    "document_id": str(document_id),
                    "client_id": str(client_id),
                    "title": title,
                    "chunk_index": i,
                    "chunk_text": chunk,
                },
            }
        )

    try:
        resp = await client.put(
            f"/collections/{name}/points",
            params={"wait": "true"},
            json={"points": points},
        )
        if resp.is_error:
            raise QdrantAPIError(f"Failed to upsert points to Qdrant: {resp.text}")
    except httpx2.TimeoutException as exc:
        raise QdrantTimeoutError(f"Timeout upserting points to Qdrant: {exc}") from exc
    except httpx2.NetworkError as exc:
        raise QdrantNetworkError(f"Network error upserting points to Qdrant: {exc}") from exc


@retry_transient(QdrantNetworkError, QdrantTimeoutError)
async def delete_document_points(
    document_id: UUID,
    collection_name: str | None = None,
) -> None:
    """Delete all vector points associated with a document_id."""
    name = collection_name or config.QDRANT_COLLECTION
    client = get_qdrant_client()

    try:
        resp = await client.post(
            f"/collections/{name}/points/delete",
            params={"wait": "true"},
            json={
                "filter": {
                    "must": [
                        {
                            "key": "document_id",
                            "match": {"value": str(document_id)},
                        }
                    ]
                }
            },
        )
        if resp.is_error:
            raise QdrantAPIError(f"Failed to delete points from Qdrant: {resp.text}")
    except httpx2.TimeoutException as exc:
        log.warning("Timeout deleting points from Qdrant", public_id=str(document_id), error=str(exc))
    except httpx2.NetworkError as exc:
        log.warning("Network error deleting points from Qdrant", public_id=str(document_id), error=str(exc))
    except QdrantError as exc:
        log.warning("Qdrant error deleting points", public_id=str(document_id), error=str(exc))


@retry_transient(QdrantNetworkError, QdrantTimeoutError)
async def search_document_chunks(
    vector: list[float],
    limit: int = 10,
    score_threshold: float | None = None,
    collection_name: str | None = None,
) -> list[dict[str, Any]]:
    """Search vector points in Qdrant using cosine similarity."""
    name = collection_name or config.QDRANT_COLLECTION
    client = get_qdrant_client()

    payload: dict[str, Any] = {
        "vector": vector,
        "limit": limit,
        "with_payload": True,
    }
    if score_threshold is not None:
        payload["score_threshold"] = score_threshold

    try:
        resp = await client.post(
            f"/collections/{name}/points/search",
            json=payload,
        )
        if resp.is_error:
            raise QdrantAPIError(f"Failed to search points in Qdrant: {resp.text}")
        data = resp.json()
        result = data.get("result", [])
        if isinstance(result, list):
            return [item for item in result if isinstance(item, dict)]
        return []
    except httpx2.TimeoutException as exc:
        raise QdrantTimeoutError(f"Timeout searching points in Qdrant: {exc}") from exc
    except httpx2.NetworkError as exc:
        raise QdrantNetworkError(f"Network error searching points in Qdrant: {exc}") from exc
