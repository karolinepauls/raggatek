"""External API integration clients."""

from __future__ import annotations

from api.clients.openrouter import (
    OpenRouterAPIError,
    OpenRouterAuthError,
    OpenRouterNetworkError,
    OpenRouterRateLimitError,
    OpenRouterServerError,
    OpenRouterTimeoutError,
    create_embeddings,
    create_summary,
)
from api.clients.qdrant import (
    QdrantAPIError,
    QdrantError,
    QdrantNetworkError,
    QdrantTimeoutError,
    delete_document_points,
    ensure_collection,
    upsert_document_chunks,
)
from api.clients.retry import retry_rate_limit, retry_transient

__all__ = [
    "OpenRouterAPIError",
    "OpenRouterAuthError",
    "OpenRouterNetworkError",
    "OpenRouterRateLimitError",
    "OpenRouterServerError",
    "OpenRouterTimeoutError",
    "QdrantAPIError",
    "QdrantError",
    "QdrantNetworkError",
    "QdrantTimeoutError",
    "create_embeddings",
    "create_summary",
    "delete_document_points",
    "ensure_collection",
    "retry_rate_limit",
    "retry_transient",
    "upsert_document_chunks",
]
