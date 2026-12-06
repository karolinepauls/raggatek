"""DBOS initialization and lifecycle management."""

from __future__ import annotations

import asyncio

import logstruct
from dbos import DBOS, DBOSClient, DBOSConfig

from api import config

log = logstruct.getLogger(__name__)

DOCUMENT_QUEUE = "document-ingestion"
DBOS_APP_NAME = "nevis-search"

_dbos_client: DBOSClient | None = None


def get_dbos_client() -> DBOSClient:
    """Get or construct a DBOS client."""
    global _dbos_client
    if _dbos_client is None:
        _dbos_client = DBOSClient(
            system_database_url=config.postgres_url(),
            application_name=DBOS_APP_NAME,
            lazy=True,
        )
    return _dbos_client


def destroy_dbos() -> None:
    """Destroy the DBOS runtime and reset client and executor."""
    global _dbos_client
    if _dbos_client is not None:
        _dbos_client.destroy()
        _dbos_client = None
    DBOS.destroy(destroy_registry=False)
    try:
        loop = asyncio.get_running_loop()
        setattr(loop, "_default_executor", None)
    except RuntimeError:
        pass
    log.info("Destroyed DBOS runtime")


def recreate_dbos_client() -> None:
    """Reset DBOS runtime and client for test execution."""
    destroy_dbos()
    conf: DBOSConfig = {
        "name": DBOS_APP_NAME,
        "system_database_url": config.postgres_url(),
        "log_level": "WARNING",
    }
    DBOS(config=conf)
    DBOS.listen_queues([])
    DBOS.launch()


def init_dbos(as_worker: bool = True) -> None:
    """Configure DBOS worker with Postgres connection and queue listener."""
    conf: DBOSConfig = {
        "name": DBOS_APP_NAME,
        "system_database_url": config.postgres_url(),
        "log_level": "WARNING",
    }
    DBOS(config=conf)
    if as_worker:
        DBOS.listen_queues([DOCUMENT_QUEUE])
    else:
        DBOS.listen_queues([])

    log.info("Initialised DBOS runtime configuration", as_worker=as_worker)


async def launch_dbos(as_worker: bool = False) -> None:
    """Launch the DBOS runtime and register queues."""
    DBOS.launch()
    await DBOS.register_queue_async(DOCUMENT_QUEUE)
    log.info("Launched DBOS runtime", as_worker=as_worker)
