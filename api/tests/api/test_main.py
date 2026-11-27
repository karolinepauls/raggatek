from http import HTTPStatus
from unittest.mock import patch

from httpx2 import AsyncClient
from pytest import FixtureRequest
from sqlalchemy.ext.asyncio import AsyncSession

from api import config, db


async def test_health(
    client_wrapped_view_errors: AsyncClient,
    session: AsyncSession,
    request: FixtureRequest,
) -> None:
    response_ok = await client_wrapped_view_errors.get("/health")
    response_ok.raise_for_status()

    request.addfinalizer(db.recreate_engine_and_session)
    with patch.object(config, "POSTGRES_DB", "bad_db_name"):
        await db.engine.dispose()
        db.recreate_engine_and_session()

        response_err = await client_wrapped_view_errors.get("/health")
        assert response_err.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
