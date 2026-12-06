"""Standalone DBOS worker entrypoint for background workflow execution."""

from __future__ import annotations

import asyncio
import signal
import sys
from contextlib import suppress

import logstruct

from api.workflows.dbos_app import destroy_dbos, init_dbos, launch_dbos

log = logstruct.getLogger(__name__)


async def run_worker() -> None:
    """Initialize and run the DBOS background worker until stopped."""
    log.info("Starting Nevis Search DBOS worker process")
    init_dbos(as_worker=True)
    await launch_dbos(as_worker=True)

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()

    for sig in (signal.SIGINT, signal.SIGTERM):
        with suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop_event.set)

    log.info("DBOS worker is actively listening for workflows. Press Ctrl+C to stop.")
    try:
        await stop_event.wait()
    except (asyncio.CancelledError, KeyboardInterrupt):
        pass
    finally:
        log.info("Shutting down DBOS worker process")
        destroy_dbos()


def main() -> None:
    try:
        asyncio.run(run_worker())
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
