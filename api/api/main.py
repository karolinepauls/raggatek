from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Literal

import logstruct
from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import select

from api import config
from api.db import AsyncSession
from api.v0 import v0_router
from api.v0.search.views import router as search_router

log = logstruct.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    """Manage application startup and shutdown lifecycles."""
    yield


async def request_log_context(request: Request) -> AsyncGenerator[None]:
    """Enter the API-level logstruct context scope.

    Logging variables added with `logstruct.add_context` in dependencies/views below this main scope will be
    cleaned up by the end of this scope.
    """
    request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
    with logstruct.context_scope(
        request_id=request_id,
        method=request.method,
        path=request.url.path,
    ):
        yield


app = FastAPI(
    title="API",
    dependencies=[Depends(request_log_context)],
    lifespan=lifespan,
)

if config.CORS_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

app.include_router(v0_router)
app.include_router(search_router)


class HealthResponse(BaseModel):
    status: Literal["ok"]


@app.get("/health")
async def health(
    session: AsyncSession,
) -> HealthResponse:
    """Health endpoint verifying DB connectivity."""
    await session.execute(select(1))
    return HealthResponse(status="ok")
