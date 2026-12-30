"""Bringing the database to the shape this version of the code expects."""

import asyncio
import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from alembic.util import CommandError
from sqlalchemy import Connection, text
from sqlalchemy.exc import OperationalError

from dobby.core.errors import Unavailable

from .session import Database

log = logging.getLogger(__name__)

_LOCK = 0x0D0BB1  # any number that nothing else in this database uses
_POLL_SECONDS = 0.5


def alembic_config() -> Config:
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    return config


async def upgrade(database: Database, *, wait_seconds: float = 60) -> None:
    """Apply outstanding migrations. Processes that start together take turns."""
    await _wait_for_connection(database, wait_seconds)
    async with database.engine.begin() as connection:
        await connection.execute(text("SELECT pg_advisory_xact_lock(:lock)"), {"lock": _LOCK})
        await connection.run_sync(_upgrade)


async def wait_for_schema(database: Database, *, wait_seconds: float = 120) -> None:
    """Return once the API has applied the migrations this code needs."""
    await _wait_for_connection(database, wait_seconds)
    wanted = ScriptDirectory.from_config(alembic_config()).get_current_head()
    found: str | None = None
    try:
        async with asyncio.timeout(wait_seconds):
            while True:
                async with database.engine.connect() as connection:
                    found = await connection.run_sync(_revision)
                if found == wanted:
                    return
                await asyncio.sleep(_POLL_SECONDS)
    except TimeoutError as error:
        raise Unavailable(
            f"The database is at revision {found or 'none'} and this version needs {wanted}. "
            "Check that the api service started and runs the same version."
        ) from error


def _upgrade(connection: Connection) -> None:
    config = alembic_config()
    config.attributes["connection"] = connection
    try:
        command.upgrade(config, "head")
    except CommandError as error:
        raise Unavailable(
            f"The database could not be upgraded: {error}. If it was last used by a newer version "
            "of Dobby, run that version or restore a backup."
        ) from error


def _revision(connection: Connection) -> str | None:
    return MigrationContext.configure(connection).get_current_revision()


async def _wait_for_connection(database: Database, wait_seconds: float) -> None:
    cause: OperationalError | None = None
    try:
        async with asyncio.timeout(wait_seconds):
            while True:
                try:
                    async with database.engine.connect():
                        return
                except OperationalError as error:
                    cause = error
                    log.info("Waiting for the database")
                    await asyncio.sleep(_POLL_SECONDS)
    except TimeoutError as error:
        raise Unavailable(
            f"The database did not answer within {wait_seconds:.0f} seconds. Check that the db "
            f"service is running and that DOBBY_DATABASE_URL is right. Last answer: {cause}"
        ) from error
