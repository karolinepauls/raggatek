"""Database engine, session, and declarative base."""

from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext import asyncio as sqlalchemy_asyncio
from sqlalchemy.orm import DeclarativeBase

from api import config


def create_async_engine() -> sqlalchemy_asyncio.AsyncEngine:
    return sqlalchemy_asyncio.create_async_engine(
        config.postgres_url(),
        pool_pre_ping=True,
        pool_size=config.POSTGRES_POOL_SIZE,
        max_overflow=config.POSTGRES_POOL_OVERFLOW,
        pool_timeout=config.POSTGRES_POOL_TIMEOUT,
        pool_recycle=config.POSTGRES_POOL_RECYCLE,
    )


engine = create_async_engine()
Session = sqlalchemy_asyncio.async_sessionmaker(bind=engine, expire_on_commit=False)


def recreate_engine_and_session() -> None:
    global engine
    engine = create_async_engine()
    Session.configure(bind=engine, expire_on_commit=False)


async def get_async_session() -> AsyncGenerator[sqlalchemy_asyncio.AsyncSession]:
    async with Session() as s:
        yield s


AsyncSession = Annotated[sqlalchemy_asyncio.AsyncSession, Depends(get_async_session)]


class Base(DeclarativeBase):
    def __repr__(self) -> str:
        # Display the ID if it's available.
        if pk := self.__dict__.get("id"):
            return f"<{self.__class__.__name__} {str(pk)!r}>"
        return super().__repr__()
