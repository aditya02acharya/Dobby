"""The connection pool and the transaction boundary."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import psycopg
from sqlalchemy import exc
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from dobby.core.canonical import to_json

# The server is away, starting again or too busy. What was asked is not at fault, so trying the same
# later is right.
DATABASE_AWAY = (
    exc.OperationalError,
    exc.InterfaceError,
    exc.TimeoutError,
    psycopg.OperationalError,
)


class Database:
    def __init__(self, url: str, *, pool_size: int = 10) -> None:
        self._url = make_url(url).set(drivername="postgresql+psycopg")
        self.engine: AsyncEngine = create_async_engine(
            self._url,
            pool_size=pool_size,
            max_overflow=10,
            pool_pre_ping=True,  # Postgres may have restarted since the connection was last used
            json_serializer=to_json,
            hide_parameters=True,  # errors are logged, and the values are people's own material
            # Followers of the event log wait for open transactions, so none may be forgotten.
            connect_args={"options": "-c idle_in_transaction_session_timeout=60s"},
        )
        self._sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    @property
    def dsn(self) -> str:
        """For a connection of its own outside the pool, as listening needs."""
        return self._url.set(drivername="postgresql").render_as_string(hide_password=False)

    @asynccontextmanager
    async def session(self) -> AsyncGenerator[AsyncSession]:
        """One transaction. It commits when the block ends and rolls back if the block raises."""
        async with self._sessions.begin() as session:
            yield session

    async def close(self) -> None:
        await self.engine.dispose()
