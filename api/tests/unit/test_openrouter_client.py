from __future__ import annotations

import pytest
import respx

from api import config
from api.clients.openrouter import (
    OpenRouterAPIError,
    OpenRouterRateLimitError,
    create_chat_completion,
    create_embeddings,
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


async def test_create_chat_completion_success(httpx2_mock: respx.Router) -> None:
    httpx2_mock.post(f"{config.OPENROUTER_BASE_URL}/chat/completions").respond(
        200,
        json={
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "Model output response text.",
                    }
                }
            ]
        },
    )

    result = await create_chat_completion(
        messages=[{"role": "user", "content": "Hello"}],
        model="google/gemma-4-26b-a4b-it:free",
    )
    assert result == "Model output response text."


async def test_create_chat_completion_rate_limit_raises_error(httpx2_mock: respx.Router) -> None:
    httpx2_mock.post(f"{config.OPENROUTER_BASE_URL}/chat/completions").respond(
        429,
        text="Rate limit exceeded",
    )

    with pytest.raises(OpenRouterRateLimitError):
        await create_chat_completion(
            messages=[{"role": "user", "content": "Hello"}],
            model="google/gemma-4-26b-a4b-it:free",
        )


async def test_create_chat_completion_upstream_error(httpx2_mock: respx.Router) -> None:
    httpx2_mock.post(f"{config.OPENROUTER_BASE_URL}/chat/completions").respond(
        500,
        text="Internal server error",
    )

    with pytest.raises(OpenRouterAPIError):
        await create_chat_completion(
            messages=[{"role": "user", "content": "Hello"}],
            model="google/gemma-4-26b-a4b-it:free",
        )
