"""A job with two sources, and a reviewer that answers through the real mock gateway."""

from collections.abc import Callable, Generator
from dataclasses import dataclass, field
from typing import Any

import pytest
from mock_gateway.model import Model
from mock_gateway.reply import Reply
from mock_gateway.request import ModelRequest
from mock_gateway.scripting import answer
from mock_gateway.settings import Settings as MockSettings
from mock_gateway.testing import running_gateway

from dobby.contract import GatewayWrite
from dobby.services import Services
from tests.support.buses import Desk, open_desk


@dataclass
class ScriptedReviewer:
    """Finds everything supported and unchallenged, unless a test decides otherwise."""

    support: Callable[[str], str] = lambda _: "supported"
    challenges: list[dict[str, Any]] = field(default_factory=list)
    failure: Exception | None = None
    supports_asked: list[str] = field(default_factory=list)
    challenges_asked: list[str] = field(default_factory=list)

    def respond(self, request: ModelRequest) -> Reply:
        text = "\n".join(each.text for each in request.messages if each.role == "user")
        if "<claims>" in text:
            self.challenges_asked.append(text)
        else:
            self.supports_asked.append(text)
        if self.failure:
            raise self.failure
        if "<claims>" in text:
            return answer(request, challenges=self.challenges)
        return answer(request, missing="", verdict=self.support(text), narrower="")

    def model(self) -> Model:
        return Model("test/reviewer", "Reviewer", "", self.respond, vision=False)


@pytest.fixture(scope="session")
def shared_reviewer() -> ScriptedReviewer:
    return ScriptedReviewer()


@pytest.fixture(scope="session")
def mock_url(shared_reviewer: ScriptedReviewer) -> Generator[str]:
    with running_gateway(MockSettings(), [shared_reviewer.model()]) as url:
        yield f"{url}/v1"


@pytest.fixture
def reviewer(shared_reviewer: ScriptedReviewer) -> ScriptedReviewer:
    vars(shared_reviewer).update(vars(ScriptedReviewer()))
    return shared_reviewer


@pytest.fixture
async def desk(services: Services) -> Desk:
    return await open_desk(services)


@pytest.fixture
async def reviewer_ref(services: Services, mock_url: str, reviewer: ScriptedReviewer) -> str:
    owner = (await services.people.everyone())[0]
    gateway = await services.gateways.add(
        GatewayWrite(name="Mock", preset="demo", base_url=mock_url), owner
    )
    assert gateway.status == "ok", gateway.status_detail
    return f"{gateway.id}/test/reviewer"
