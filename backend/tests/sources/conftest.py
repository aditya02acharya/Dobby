from collections.abc import AsyncGenerator, Generator

import pytest

from dobby.sources.addresses import PrivateHosts
from dobby.sources.fetch import Fetcher
from dobby.sources.transport import GuardedTransport
from tests.support.clock import FakeClock
from tests.support.web import Site, running_site


@pytest.fixture
def site() -> Generator[Site]:
    with running_site() as site:
        yield site


@pytest.fixture
async def fetcher(site: Site, clock: FakeClock) -> AsyncGenerator[Fetcher]:
    """May read the test's own site, and is otherwise as strict as in production."""
    transport = GuardedTransport(PrivateHosts.read([f"127.0.0.1:{site.port}"]))
    fetcher = Fetcher(transport, clock, max_bytes=200_000, seconds=2)
    yield fetcher
    await fetcher.close()
