"""Fixtures for tests that use a real Postgres and the real app.

Each test has its own database, copied from one migrated template, so tests may commit, listen
and take advisory locks as the product does.
"""

import asyncio
import secrets
from collections.abc import AsyncGenerator, Generator
from pathlib import Path

import httpx2
import pytest
import uvicorn
from fastapi import FastAPI
from pydantic import SecretStr

from dobby.core.config import Settings
from dobby.main import create_app
from dobby.services import Services, build_services
from dobby.store.migrate import upgrade
from dobby.store.session import Database
from tests.support import postgres, sandbox
from tests.support.clock import FakeClock


@pytest.fixture(scope="session")
def postgres_url() -> Generator[str]:
    """A server to create databases on."""
    with postgres.server() as url:
        yield url


@pytest.fixture(scope="session")
def template(postgres_url: str) -> Generator[str]:
    """The name of a migrated database that nobody connects to."""
    name = f"dobby_template_{secrets.token_hex(6)}"
    url = postgres.create_database(postgres_url, name)

    async def migrate() -> None:
        database = Database(url)
        await upgrade(database)
        await database.close()

    asyncio.run(migrate())
    yield name
    postgres.drop_database(postgres_url, name)


@pytest.fixture(scope="session")
def sandbox_server() -> Generator[tuple[str, str]]:
    """URL and token of the real sandbox. Its jobs do not see each other, so tests share it."""
    if not sandbox.available():
        pytest.skip("needs the sandbox image")
    with sandbox.running_sandbox() as address:
        yield address


@pytest.fixture
def empty_database_url(postgres_url: str) -> Generator[str]:
    """A database without any tables."""
    name = f"dobby_empty_{secrets.token_hex(6)}"
    yield postgres.create_database(postgres_url, name)
    postgres.drop_database(postgres_url, name)


@pytest.fixture
def database_url(postgres_url: str, template: str) -> Generator[str]:
    name = f"dobby_test_{secrets.token_hex(6)}"
    yield postgres.create_database(postgres_url, name, template=template)
    postgres.drop_database(postgres_url, name)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def settings(database_url: str, tmp_path: Path) -> Settings:
    return Settings(
        database_url=SecretStr(database_url),
        blob_dir=tmp_path / "blobs",
        key_file=tmp_path / "keys" / "master.json",
        max_upload_mb=1,
    )


@pytest.fixture
async def services(settings: Settings, clock: FakeClock) -> AsyncGenerator[Services]:
    """Everything the product runs on, with time under the test's control."""
    services = build_services(settings, clock)
    await services.prepare()
    yield services
    await services.close()


@pytest.fixture
def database(services: Services) -> Database:
    return services.database


@pytest.fixture
async def app(services: Services) -> AsyncGenerator[FastAPI]:
    app = create_app(services)
    async with app.router.lifespan_context(app):
        yield app


@pytest.fixture
async def client(app: FastAPI) -> AsyncGenerator[httpx2.AsyncClient]:
    """Calls the app directly. It returns whole responses, so use `server_url` for streams."""
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport, base_url="http://localhost/api") as client:
        yield client


@pytest.fixture
async def server_url(services: Services) -> AsyncGenerator[str]:
    """The app behind a real socket."""
    config = uvicorn.Config(
        create_app(services), port=0, log_config=None, timeout_graceful_shutdown=1
    )
    server = uvicorn.Server(config)
    serving = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://localhost:{port}/api"
    services.events.end_streams()
    server.should_exit = True
    await serving
