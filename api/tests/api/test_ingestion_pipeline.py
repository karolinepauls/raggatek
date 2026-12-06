from __future__ import annotations

import respx
from httpx2 import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api import config
from api.models import Client, Document
from api.workflows.ingest import MAX_SUMMARY_LENGTH, create_summary, ingest_document


async def test_ingest_document_happy_path(
    api: AsyncClient,
    session: AsyncSession,
    client: Client,
    documents: list[Document],
    httpx2_mock: respx.Router,
) -> None:
    doc = documents[0]

    # Mock OpenRouter embeddings
    httpx2_mock.post(f"{config.OPENROUTER_BASE_URL}/embeddings").respond(
        200,
        json={
            "object": "list",
            "data": [{"object": "embedding", "index": 0, "embedding": [0.05] * 1024}],
            "model": config.OPENROUTER_EMBEDDING_MODEL,
        },
    )

    # Mock Qdrant endpoints
    httpx2_mock.get(f"{config.qdrant_url()}/collections/{config.QDRANT_COLLECTION}").respond(
        200,
        json={"result": {"status": "green"}},
    )
    httpx2_mock.post(f"{config.qdrant_url()}/collections/{config.QDRANT_COLLECTION}/points/delete").respond(
        200,
        json={"result": {"status": "completed"}},
    )
    httpx2_mock.put(f"{config.qdrant_url()}/collections/{config.QDRANT_COLLECTION}/points").respond(
        200,
        json={"result": {"status": "completed"}},
    )

    # Mock OpenRouter summary
    httpx2_mock.post(f"{config.OPENROUTER_BASE_URL}/chat/completions").respond(
        200,
        json={
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "A high-level overview of portfolio strategies.",
                    }
                }
            ]
        },
    )

    await ingest_document(doc.pub_id, wait=True)

    await session.refresh(doc)
    assert doc.state == "ready"
    assert doc.summary == "A high-level overview of portfolio strategies."
    assert doc.embedding_failure_count == 0
    assert doc.summary_failure_count == 0


async def test_ingest_document_summary_failure_keeps_document_ready(
    api: AsyncClient,
    session: AsyncSession,
    client: Client,
    documents: list[Document],
    httpx2_mock: respx.Router,
) -> None:
    doc = documents[0]

    # Mock OpenRouter embeddings success
    httpx2_mock.post(f"{config.OPENROUTER_BASE_URL}/embeddings").respond(
        200,
        json={
            "object": "list",
            "data": [{"object": "embedding", "index": 0, "embedding": [0.05] * 1024}],
            "model": config.OPENROUTER_EMBEDDING_MODEL,
        },
    )

    # Mock Qdrant
    httpx2_mock.get(f"{config.qdrant_url()}/collections/{config.QDRANT_COLLECTION}").respond(200)
    httpx2_mock.post(f"{config.qdrant_url()}/collections/{config.QDRANT_COLLECTION}/points/delete").respond(
        200
    )
    httpx2_mock.put(f"{config.qdrant_url()}/collections/{config.QDRANT_COLLECTION}/points").respond(200)

    # Mock OpenRouter summary rate-limit (429)
    httpx2_mock.post(f"{config.OPENROUTER_BASE_URL}/chat/completions").respond(
        429,
        text="Rate limited on free tier",
    )

    await ingest_document(doc.pub_id, wait=True)

    await session.refresh(doc)
    assert doc.state == "ready"
    assert doc.summary is None
    assert doc.embedding_failure_count == 0
    assert doc.summary_failure_count == 1


async def test_api_document_creation_triggers_background_ingestion(
    api: AsyncClient,
    session: AsyncSession,
    client: Client,
    httpx2_mock: respx.Router,
) -> None:
    # Mock OpenRouter embeddings
    httpx2_mock.post(f"{config.OPENROUTER_BASE_URL}/embeddings").respond(
        200,
        json={
            "object": "list",
            "data": [{"object": "embedding", "index": 0, "embedding": [0.05] * 1024}],
            "model": config.OPENROUTER_EMBEDDING_MODEL,
        },
    )

    # Mock Qdrant endpoints
    httpx2_mock.get(f"{config.qdrant_url()}/collections/{config.QDRANT_COLLECTION}").respond(
        200,
        json={"result": {"status": "green"}},
    )
    httpx2_mock.post(f"{config.qdrant_url()}/collections/{config.QDRANT_COLLECTION}/points/delete").respond(
        200,
        json={"result": {"status": "completed"}},
    )
    httpx2_mock.put(f"{config.qdrant_url()}/collections/{config.QDRANT_COLLECTION}/points").respond(
        200,
        json={"result": {"status": "completed"}},
    )

    # Mock OpenRouter summary
    httpx2_mock.post(f"{config.OPENROUTER_BASE_URL}/chat/completions").respond(
        200,
        json={
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "Summary generated via DBOS workflow.",
                    }
                }
            ]
        },
    )

    resp = await api.post(
        f"/v0/clients/{client.id}/documents",
        json={"title": "Autonomous Ingestion", "content": "Full text to embed and summarize."},
    )
    assert resp.status_code == 201
    doc_id = resp.json()["id"]

    refreshed = (await session.execute(select(Document).where(Document.pub_id == doc_id))).scalar_one()
    assert refreshed.state == "pending"

    # In tests, execute the queued workflow explicitly (isolated from worker)
    await ingest_document(refreshed.pub_id)

    await session.refresh(refreshed)
    assert refreshed.state == "ready"
    assert refreshed.summary == "Summary generated via DBOS workflow."
    assert refreshed.embedding_failure_count == 0
    assert refreshed.summary_failure_count == 0


async def test_ingest_document_embedding_failure_transitions_to_failed(
    api: AsyncClient,
    session: AsyncSession,
    client: Client,
    documents: list[Document],
    httpx2_mock: respx.Router,
) -> None:
    doc = documents[0]

    # Mock OpenRouter embeddings error (500)
    httpx2_mock.post(f"{config.OPENROUTER_BASE_URL}/embeddings").respond(
        500,
        text="Internal provider failure",
    )

    # Attempt 1
    await ingest_document(doc.pub_id, wait=True)
    await session.refresh(doc)
    assert doc.state == "pending"
    assert doc.embedding_failure_count == 1

    # Attempt 2
    await ingest_document(doc.pub_id, wait=True)
    await session.refresh(doc)
    assert doc.state == "pending"
    assert doc.embedding_failure_count == 2

    # Attempt 3 (reaches MAX_EMBEDDING_FAILURES = 3)
    await ingest_document(doc.pub_id, wait=True)
    await session.refresh(doc)
    assert doc.state == "failed"
    assert doc.embedding_failure_count == 3


async def test_create_summary_fallback_on_primary_rate_limit(httpx2_mock: respx.Router) -> None:
    httpx2_mock.post(
        f"{config.OPENROUTER_BASE_URL}/chat/completions",
        json__model=config.OPENROUTER_SUMMARY_MODEL,
    ).respond(429, text="Rate limit exceeded")

    httpx2_mock.post(
        f"{config.OPENROUTER_BASE_URL}/chat/completions",
        json__model=config.OPENROUTER_SUMMARY_FALLBACK_MODEL,
    ).respond(
        200,
        json={"choices": [{"message": {"content": "Fallback summary from Mistral Nemo."}}]},
    )

    summary = await create_summary("Some document content.")
    assert summary == "Fallback summary from Mistral Nemo."


async def test_create_summary_empty_text() -> None:
    assert await create_summary("   ") is None


async def test_create_summary_validates_and_caps_max_length(httpx2_mock: respx.Router) -> None:
    excessively_long_summary = "A" * 1500
    httpx2_mock.post(f"{config.OPENROUTER_BASE_URL}/chat/completions").respond(
        200,
        json={"choices": [{"message": {"content": excessively_long_summary}}]},
    )

    summary = await create_summary("Short doc.")
    assert summary is not None
    assert len(summary) == MAX_SUMMARY_LENGTH
