"""Models that learn and are tried, behind the mock gateway, and people who own memories."""

from collections.abc import Generator

import pytest
from mock_gateway.errors import GatewayError
from mock_gateway.model import Model
from mock_gateway.reply import Reply
from mock_gateway.request import ModelRequest
from mock_gateway.scripting import answer
from mock_gateway.testing import running_gateway

from dobby.contract import GatewayWrite, Person
from dobby.learning.tasks import all_tasks
from dobby.services import Services
from tests.support.company import configure, owner, people

__all__ = ["owner", "people"]

GOOD = "Compare amounts only on the same basis."
"""Advice that the pupil needs in order to do anything right."""

BAD = "Answer with a single word."
"""Advice that makes the expert fail."""


def _right_answer(request: ModelRequest) -> str:
    task = next(task for task in all_tasks() if task.request in request.last_user)
    return ". ".join(group[0] for group in task.must)


def _pupil(request: ModelRequest) -> Reply:
    return Reply(text=_right_answer(request) if GOOD in request.system else "I cannot say.")


def _expert(request: ModelRequest) -> Reply:
    return Reply(text="Yes." if BAD in request.system else _right_answer(request))


def _learner(request: ModelRequest) -> Reply:
    """Proposes two lessons: a sound one, and one that cites something nobody ever said."""
    sound = {
        "kind": "method",
        "text": "Before comparing prices, bring them to the same basis: with or without VAT.",
        "applies_to": "comparison, prices",
        "evidence": "Offer A is without VAT and offer B is not",
    }
    invented = {
        "kind": "method",
        "text": "Always read the terms of delivery first.",
        "applies_to": "document",
        "evidence": "The terms of delivery were overlooked",
    }
    return answer(request, lessons=[sound, invented])


def _broken(request: ModelRequest) -> Reply:
    raise GatewayError(400, "This model is broken.")


@pytest.fixture(scope="session")
def school_url() -> Generator[str]:
    models = [
        Model("test/pupil", "Pupil", "Needs advice.", _pupil),
        Model("test/expert", "Expert", "Needs no advice.", _expert),
        Model("test/learner", "Learner", "Proposes lessons.", _learner),
        Model("test/broken", "Broken", "Answers nothing.", _broken),
    ]
    with running_gateway(extra_models=models) as url:
        yield f"{url}/v1"


@pytest.fixture
async def school(services: Services, owner: Person, school_url: str) -> str:
    """The gateway with these models. Gives the beginning of their references."""
    write = GatewayWrite(name="Mock", preset="demo", base_url=school_url)
    gateway = await services.gateways.add(write, owner)
    await configure(services, owner, default_model=f"{gateway.id}/test/pupil")
    return f"{gateway.id}/test/"
