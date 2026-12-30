"""A model that does as well as its instructions, behind the mock gateway and the real client."""

from collections.abc import Generator
from decimal import Decimal
from pathlib import Path

import pytest
from mock_gateway.errors import GatewayError
from mock_gateway.model import Model
from mock_gateway.reply import Reply
from mock_gateway.request import ModelRequest
from mock_gateway.scripting import answer
from mock_gateway.testing import running_gateway

from dobby.contract import GatewayWrite
from dobby.services import Services
from evals.cases import load
from evals.commands import Order

RULE = "Compare the numbers, units and dates one by one."
"""With this sentence in its instructions the model judges rightly, and without it carelessly."""


def judge(request: ModelRequest) -> Reply:
    if "You improve the instructions" in request.system:
        current = request.last_user.partition("<instructions>")[2].partition("</instructions>")[0]
        words = f"{current.strip()}\n- {RULE}"
        return answer(request, cause="It overlooks numbers.", instructions=words)
    verdict = "supported"
    if RULE in request.system:
        case = next(
            case
            for case in load("support_review")
            if case.text("claim") in request.last_user and case.text("passage") in request.last_user
        )
        verdict = case.expect["verdict"][0]
    return answer(request, missing="", verdict=verdict, narrower="")


def useless_writer(request: ModelRequest) -> Reply:
    if "You improve the instructions" in request.system:
        return answer(request, cause="?", instructions="Judge {{everything}}.")
    return judge(request)


def learner(request: ModelRequest) -> Reply:
    """Always suggests the same, which only one of the records bears out."""
    found = {
        "about": "method",
        "text": "Before comparing prices, bring them to the same basis: all with or without VAT.",
        "kinds": [],
        "evidence": "Offer A is quoted without VAT and offer B with VAT",
        "earlier": "one of them has no VAT in it",
    }
    if request.wanted_schema:
        return answer(request, suggestions=[found])
    return Reply(text="37,800 and 38,700")


def broken(request: ModelRequest) -> Reply:
    raise GatewayError(400, "This model is broken.")


@pytest.fixture(scope="session")
def eval_gateway() -> Generator[str]:
    models = [
        Model("test/judge", "Judge", "As good as its instructions.", judge),
        Model("test/useless-writer", "Useless writer", "Cannot write.", useless_writer),
        Model("test/learner", "Learner", "Suggests what to keep.", learner),
        Model("test/broken", "Broken", "Answers nothing.", broken),
    ]
    with running_gateway(extra_models=models) as url:
        yield f"{url}/v1"


@pytest.fixture
async def evaluated(services: Services, eval_gateway: str) -> Services:
    owner = (await services.people.everyone())[0]
    write = GatewayWrite(name="Mock", preset="demo", base_url=eval_gateway)
    await services.gateways.add(write, owner)
    return services


@pytest.fixture
def order(tmp_path: Path) -> Order:
    return Order("support_review", "Mock/test/judge", tmp_path / "results", Decimal(5))


@pytest.fixture
def heard() -> list[str]:
    return []
