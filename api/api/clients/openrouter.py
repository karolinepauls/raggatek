"""OpenRouter API client for embeddings and completions.

Rationale for custom client:
- Reuses the project's standard `httpx2` library (0 added bytes vs ~2.5MB for the official SDK).
- Eliminates Speakeasy SDK cold-import penalties (hundreds of generated endpoint files, ~150-300ms).
- Enables 100% offline, zero-monkeypatch test interception via `pytest-httpx2` (`httpx2_mock`),
  which the official SDK bypasses because it hardcodes standard `httpx`.
- Exposes clean module-level functions with isolated Tenacity retry schedules and a shared
  `asyncio.Semaphore` without requiring adapter boilerplate.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Sequence
from typing import Any

import httpx2
import logstruct

from api import config
from api.clients.retry import retry_rate_limit, retry_transient

log = logstruct.getLogger(__name__)


class OpenRouterAPIError(Exception):
    """Base exception for OpenRouter integration errors."""


class OpenRouterNetworkError(OpenRouterAPIError):
    """Network transport or connection failure."""


class OpenRouterTimeoutError(OpenRouterNetworkError):
    """Timeout waiting for OpenRouter."""


class OpenRouterRateLimitError(OpenRouterAPIError):
    """HTTP 429 rate limit error from OpenRouter."""


class OpenRouterAuthError(OpenRouterAPIError):
    """HTTP 401/403 authentication error from OpenRouter."""


class OpenRouterServerError(OpenRouterAPIError):
    """HTTP 5xx server error from OpenRouter."""


_local = threading.local()


def _get_semaphore() -> asyncio.Semaphore:
    sem = getattr(_local, "semaphore", None)
    if sem is None:
        sem = asyncio.Semaphore(config.OPENROUTER_CONCURRENCY)
        _local.semaphore = sem
    return sem


def get_client() -> httpx2.AsyncClient:
    """Return thread-local shared AsyncClient instance."""
    client = getattr(_local, "client", None)
    if client is None or client.is_closed:
        client = httpx2.AsyncClient(
            base_url=config.OPENROUTER_BASE_URL,
            timeout=httpx2.Timeout(30.0, connect=10.0),
        )
        _local.client = client
    return client


def _get_headers() -> dict[str, str]:
    headers = {
        "Content-Type": "application/json",
        "HTTP-Referer": "https://github.com/truly-min-fastapi",
        "X-OpenRouter-Title": "Nevis Search API",
    }
    if config.OPENROUTER_API_KEY:
        headers["Authorization"] = f"Bearer {config.OPENROUTER_API_KEY}"
    return headers


def _translate_status_code(status_code: int, message: str) -> None:
    if status_code in (401, 403):
        raise OpenRouterAuthError(f"OpenRouter authentication failed: {message}")
    if status_code == 429:
        raise OpenRouterRateLimitError(f"OpenRouter rate limit exceeded: {message}")
    if status_code >= 500:
        raise OpenRouterServerError(f"OpenRouter upstream server error ({status_code}): {message}")
    if status_code >= 400:
        raise OpenRouterAPIError(f"OpenRouter client error ({status_code}): {message}")
    raise OpenRouterAPIError(f"OpenRouter returned unexpected error ({status_code}): {message}")


@retry_transient(OpenRouterNetworkError, OpenRouterServerError)
@retry_rate_limit(OpenRouterRateLimitError)
async def create_embeddings(
    texts: Sequence[str],
    model: str | None = None,
) -> list[list[float]]:
    """Generate dense embeddings for a sequence of texts."""
    if not texts:
        return []

    client = get_client()
    model_name = model or config.OPENROUTER_EMBEDDING_MODEL
    payload: dict[str, Any] = {
        "model": model_name,
        "input": list(texts),
    }

    async with _get_semaphore():
        try:
            response = await client.post(
                "/embeddings",
                json=payload,
                headers=_get_headers(),
            )
        except httpx2.TimeoutException as exc:
            raise OpenRouterTimeoutError(f"OpenRouter embedding request timed out: {exc}") from exc
        except httpx2.NetworkError as exc:
            raise OpenRouterNetworkError(f"OpenRouter embedding network error: {exc}") from exc

    if response.is_error:
        _translate_status_code(response.status_code, response.text)

    data = response.json()
    items = sorted(data["data"], key=lambda x: x["index"])
    return [item["embedding"] for item in items]


@retry_transient(OpenRouterNetworkError, OpenRouterServerError)
async def create_chat_completion(
    messages: Sequence[dict[str, str]],
    model: str,
    max_tokens: int = 250,
    temperature: float = 0.2,
) -> str:
    """Execute a generic chat completion request via OpenRouter."""
    client = get_client()
    payload: dict[str, Any] = {
        "model": model,
        "messages": list(messages),
        "max_tokens": max_tokens,
        "temperature": temperature,
    }

    async with _get_semaphore():
        try:
            response = await client.post(
                "/chat/completions",
                json=payload,
                headers=_get_headers(),
            )
        except httpx2.TimeoutException as exc:
            raise OpenRouterTimeoutError(f"OpenRouter chat completion timed out: {exc}") from exc
        except httpx2.NetworkError as exc:
            raise OpenRouterNetworkError(f"OpenRouter chat completion network error: {exc}") from exc

    if response.is_error:
        _translate_status_code(response.status_code, response.text)

    data = response.json()
    choices = data.get("choices", [])
    if choices:
        content = choices[0].get("message", {}).get("content")
        if content:
            return str(content).strip()
    raise OpenRouterAPIError("OpenRouter response contained no choices or empty content")
