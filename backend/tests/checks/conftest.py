"""The real checks and gate, with a review model that each test scripts."""

from collections.abc import AsyncGenerator, Generator

import pytest
from mock_gateway.settings import Settings as MockSettings
from mock_gateway.testing import running_gateway
from pydantic import SecretStr

from dobby.checks.gap_words import FINDING, GAP_WORDS, GapWords
from dobby.contract import GatewayWrite
from dobby.core.config import Settings
from dobby.services import Services, build_services
from tests.support.clock import FakeClock

from .left import MADE_UP
from .reviewer import ScriptedReviewer
from .world import World


@pytest.fixture(scope="session")
def shared_reviewer() -> ScriptedReviewer:
    return ScriptedReviewer()


@pytest.fixture(scope="session")
def mock_url(shared_reviewer: ScriptedReviewer) -> Generator[str]:
    with running_gateway(MockSettings(), shared_reviewer.models()) as url:
        yield f"{url}/v1"


@pytest.fixture
def reviewer(shared_reviewer: ScriptedReviewer) -> ScriptedReviewer:
    """As good as new for each test."""
    vars(shared_reviewer).update(vars(ScriptedReviewer()))
    return shared_reviewer


async def _world(services: Services, mock_url: str) -> World:
    owner = (await services.people.everyone())[0]
    gateway = await services.gateways.add(
        GatewayWrite(name="Mock", preset="demo", base_url=mock_url), owner
    )
    assert gateway.status == "ok", gateway.status_detail
    return World(services, gateway.id, owner)


@pytest.fixture
async def world(services: Services, mock_url: str, reviewer: ScriptedReviewer) -> World:
    """Without a sandbox: whatever needs one cannot run."""
    return await _world(services, mock_url)


@pytest.fixture
async def lab(
    settings: Settings,
    clock: FakeClock,
    sandbox_server: tuple[str, str],
    mock_url: str,
    reviewer: ScriptedReviewer,
) -> AsyncGenerator[World]:
    """`world` with a real sandbox, as the worker has it."""
    url, token = sandbox_server
    reachable = settings.model_copy(update={"sandbox_url": url, "sandbox_token": SecretStr(token)})
    services = build_services(reachable, clock)
    await services.prepare()
    yield await _world(services, mock_url)
    await services.close()


@pytest.fixture
def made_up_words(monkeypatch: pytest.MonkeyPatch) -> None:
    """For the checks that `left` invents."""
    for each in MADE_UP:
        words = GapWords(FINDING, "it is right", "Look at it.")
        monkeypatch.setitem(GAP_WORDS, each.key, words)
