"""Shared Tenacity retry policies for API and integration clients."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar, cast

from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

F = TypeVar("F", bound=Callable[..., Any])


def retry_transient(*exception_types: type[Exception], max_attempts: int = 3) -> Callable[[F], F]:
    """Isolated retry decorator for transient network failures, timeouts, and 5xx server errors."""
    decorator = retry(
        retry=retry_if_exception_type(exception_types),
        stop=stop_after_attempt(max_attempts),
        wait=wait_exponential(multiplier=0.5, min=0.5, max=4.0),
        reraise=True,
    )
    return cast(Callable[[F], F], decorator)


def retry_rate_limit(*exception_types: type[Exception], max_attempts: int = 3) -> Callable[[F], F]:
    """Isolated retry decorator for HTTP 429 rate limits."""
    decorator = retry(
        retry=retry_if_exception_type(exception_types),
        stop=stop_after_attempt(max_attempts),
        wait=wait_exponential(multiplier=1.0, min=1.0, max=8.0),
        reraise=True,
    )
    return cast(Callable[[F], F], decorator)
