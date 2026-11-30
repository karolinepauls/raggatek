from __future__ import annotations

import pytest
import respx

from api import config
from api.clients.openrouter import (
    OpenRouterAPIError,
    create_embeddings,
    create_summary,
)


async def test_create_embeddings_success(httpx2_mock: respx.Router) -> None:
    httpx2_mock.post(f"{config.OPENROUTER_BASE_URL}/embeddings").respond(
        200,
        json={
            "object": "list",
            "data": [
                {"object": "embedding", "index": 0, "embedding": [0.1, 0.2, 0.3]},
                {"object": "embedding", "index": 1, "embedding": [0.4, 0.5, 0.6]},
            ],
            "model": config.OPENROUTER_EMBEDDING_MODEL,
        },
    )

    result = await create_embeddings(["chunk 1", "chunk 2"])
    assert len(result) == 2
    assert result[0] == [0.1, 0.2, 0.3]
    assert result[1] == [0.4, 0.5, 0.6]


async def test_create_embeddings_empty() -> None:
    result = await create_embeddings([])
    assert result == []


async def test_create_embeddings_upstream_error(httpx2_mock: respx.Router) -> None:
    httpx2_mock.post(f"{config.OPENROUTER_BASE_URL}/embeddings").respond(
        400,
        text="Invalid model",
    )

    with pytest.raises(OpenRouterAPIError, match="400"):
        await create_embeddings(["some text"])


async def test_create_summary_success(httpx2_mock: respx.Router) -> None:
    httpx2_mock.post(f"{config.OPENROUTER_BASE_URL}/chat/completions").respond(
        200,
        json={
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "This is a concise summary of the document.",
                    }
                }
            ]
        },
    )

    summary = await create_summary("Long document text content.")
    assert summary == "This is a concise summary of the document."


async def test_create_summary_rate_limit_returns_none(httpx2_mock: respx.Router) -> None:
    httpx2_mock.post(f"{config.OPENROUTER_BASE_URL}/chat/completions").respond(
        429,
        text="Rate limit exceeded on free tier",
    )

    summary = await create_summary("Long document text content.")
    assert summary is None


async def test_create_summary_empty_text() -> None:
    summary = await create_summary("   ")
    assert summary is None
