"""A job with two sources and claims about them."""

import time
from collections.abc import AsyncGenerator, Generator

import httpx2
import pytest

from dobby.contract import ClaimKind
from dobby.deliverables import Changes, Deliverables, Originals
from dobby.evidence import QuoteIn
from dobby.sandbox.client import Sandbox
from dobby.services import Services
from dobby.sources.extraction.extractor import Extractor
from tests.support import sandbox
from tests.support.buses import Desk, open_desk

DELIVERED = QuoteIn(source=1, quote="taken delivery of 120 electric buses")
IN_SERVICE = QuoteIn(source=2, quote="104 were in passenger service on 12 September 2026")


@pytest.fixture
async def desk(services: Services) -> Desk:
    """Claim 1: 120 buses were delivered. Claim 2: 104 are in service."""
    desk = await open_desk(services)
    evidences = services.evidences
    await evidences.claim(desk.job.id, "120 were delivered.", ClaimKind.FINDING, [DELIVERED])
    await evidences.claim(desk.job.id, "104 are in service.", ClaimKind.FINDING, [IN_SERVICE])
    return desk


@pytest.fixture(scope="session")
def sandbox_server() -> Generator[tuple[str, str]]:
    if not sandbox.available():
        pytest.skip("The sandbox image is not built.")
    with sandbox.running_sandbox() as (url, token):
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            try:
                if httpx2.get(f"{url}/health", timeout=2).is_success:
                    break
            except httpx2.HTTPError:
                pass
            time.sleep(0.2)
        yield url, token


@pytest.fixture
async def sandbox_client(sandbox_server: tuple[str, str]) -> AsyncGenerator[Sandbox]:
    url, token = sandbox_server
    client = Sandbox(url, lambda: token)
    yield client
    await client.close()


@pytest.fixture
def worker(services: Services, sandbox_client: Sandbox) -> Deliverables:
    """Deliverables as the worker has them: with a sandbox in reach."""
    return Deliverables(
        services.database,
        services.events,
        services.blobs,
        services.clock,
        sandbox_client,
        Extractor(services.clock),
        Originals(services.database, services.blobs, services.looks),
    )


@pytest.fixture
def changes(services: Services, sandbox_client: Sandbox) -> Changes:
    """What the worker compares, with a sandbox in reach."""
    return Changes(
        services.database,
        services.events,
        services.blobs,
        services.clock,
        sandbox_client,
        Extractor(services.clock),
    )
