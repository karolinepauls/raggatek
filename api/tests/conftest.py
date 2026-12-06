import asyncio
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic.config import Config
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

from alembic import command
from api import config, db, main
from api.models import Client, Document
from api.workflows import destroy_dbos, init_dbos, launch_dbos, recreate_dbos_client

PROJECT_ROOT = Path(__file__).parent.parent

TEST_DB_SUFFIX = "_test"
TEST_DB_NAME = config.POSTGRES_DB + "_test"
TEST_TEMPLATE_DB_NAME = config.POSTGRES_DB + "_test_template"

CLOSE_OTHER_CONNECTIONS = text("""\
SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = :db AND pid != pg_backend_pid()""")

DROP_TEST_DB = text(f"DROP DATABASE IF EXISTS {TEST_DB_NAME}")
CREATE_TEST_DB = text(f"CREATE DATABASE {TEST_DB_NAME}")

DROP_TEST_TEMPLATE = text(f"DROP DATABASE IF EXISTS {TEST_TEMPLATE_DB_NAME}")
CREATE_TEST_TEMPLATE = text(f"CREATE DATABASE {TEST_TEMPLATE_DB_NAME} TEMPLATE {TEST_DB_NAME}")
CREATE_TEST_DB_FROM_TEMPLATE = text(f"CREATE DATABASE {TEST_DB_NAME} TEMPLATE {TEST_TEMPLATE_DB_NAME}")


@pytest.fixture(scope="session", autouse=True)
def auto_configure_test_env() -> None:
    """Set test environment, db, and the embedding DB."""
    config.ENVIRONMENT = config.Environment.test
    config.POSTGRES_DB = TEST_DB_NAME
    config.QDRANT_COLLECTION = "test_documents"

    db.recreate_engine_and_session()


async def run_migrations() -> None:
    loop = asyncio.get_event_loop()

    alembic_config = Config("alembic.ini")
    alembic_config.set_main_option("sqlalchemy.url", config.postgres_url())
    await loop.run_in_executor(None, command.upgrade, alembic_config, "head")


def get_db_setup_engine() -> AsyncEngine:
    """Get an engine not connected to the dev, test, or template databases."""
    return create_async_engine(
        config.postgres_url(db="postgres"),
        isolation_level="autocommit",
    )


@pytest.fixture(scope="session")
async def db_schema() -> None:
    db_setup_engine = get_db_setup_engine()

    # Set up the test database.
    async with db_setup_engine.connect() as conn:
        await conn.execute(CLOSE_OTHER_CONNECTIONS, {"db": TEST_DB_NAME})
        await conn.execute(DROP_TEST_DB)
        await conn.execute(CREATE_TEST_DB)

    await run_migrations()

    # Initialize DBOS schema in the test database before creating the template.
    init_dbos(as_worker=True)
    await launch_dbos(as_worker=True)
    destroy_dbos()  # Leaves DBOS schema.

    # Save the test database as a template for fast restoration between tests.
    async with db_setup_engine.connect() as conn:
        await conn.execute(CLOSE_OTHER_CONNECTIONS, {"db": TEST_DB_NAME})
        await conn.execute(DROP_TEST_TEMPLATE)
        await conn.execute(CREATE_TEST_TEMPLATE)

    await db_setup_engine.dispose()


@pytest.fixture(scope="function")
async def clean_db(db_schema: None) -> None:
    destroy_dbos()
    db_setup_engine = get_db_setup_engine()

    # Restore the test DB from its template.
    async with db_setup_engine.connect() as conn:
        await conn.execute(CLOSE_OTHER_CONNECTIONS, {"db": TEST_DB_NAME})
        await conn.execute(DROP_TEST_DB)
        await conn.execute(CREATE_TEST_DB_FROM_TEMPLATE)

    await db_setup_engine.dispose()
    recreate_dbos_client()


@pytest.fixture(scope="function")
async def session(clean_db: None) -> AsyncGenerator[AsyncSession]:
    """Get an async SQLAlchemy DB session instance."""
    async for s in db.get_async_session():
        yield s
    await db.engine.dispose()


@pytest.fixture()
def app(clean_db: None) -> FastAPI:
    return main.app


def make_api_client(app: FastAPI, raise_app_exceptions: bool = True) -> AsyncClient:
    return AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=raise_app_exceptions),
        base_url="http://testapi.local",
    )


@pytest.fixture
async def api_wrapped_view_errors(app: FastAPI) -> AsyncGenerator[AsyncClient]:
    async with make_api_client(app, raise_app_exceptions=False) as client_instance:
        yield client_instance


@pytest.fixture
async def api(app: FastAPI) -> AsyncGenerator[AsyncClient]:
    async with make_api_client(app) as client_instance:
        yield client_instance


async def create_documents(
    session: AsyncSession,
    client: Client,
    count: int = 5,
) -> list[Document]:
    base_time = datetime.now(UTC)
    docs = [
        Document(
            client_id=client.priv_id,
            title=f"Doc {i}",
            content=f"Content {i}",
            created_at=base_time - timedelta(minutes=i),
        )
        for i in range(count)
    ]
    session.add_all(docs)
    await session.commit()
    for doc in docs:
        await session.refresh(doc)
    return docs


@pytest.fixture
async def client(session: AsyncSession) -> Client:
    c = Client(
        first_name="John",
        last_name="Doe",
        email="john.doe@example.com",
    )
    session.add(c)
    await session.commit()
    await session.refresh(c)
    return c


@pytest.fixture
async def documents(
    session: AsyncSession,
    client: Client,
) -> list[Document]:
    return await create_documents(session, client, count=5)
