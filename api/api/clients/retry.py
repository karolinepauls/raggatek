"""Shared Tenacity retry policies for API and integration clients."""

from __future__ import annotations

from typing import Any

from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential


def retry_transient(*exception_types: type[Exception], max_attempts: int = 3) -> Any:
    """Isolated retry decorator for transient network failures, timeouts, and 5xx server errors."""
    return retry(
        retry=retry_if_exception_type(exception_types),
        stop=stop_after_attempt(max_attempts),
        wait=wait_exponential(multiplier=0.5, min=0.5, max=4.0),
        reraise=True,
    )


def retry_rate_limit(*exception_types: type[Exception], max_attempts: int = 3) -> Any:
    """Isolated retry decorator for HTTP 429 rate limits."""
    return retry(
        retry=retry_if_exception_type(exception_types),
        stop=stop_after_attempt(max_attempts),
        wait=wait_exponential(multiplier=1.0, min=1.0, max=8.0),
        reraise=True,
    )
