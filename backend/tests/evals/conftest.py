"""A model that does as well as its instructions, behind the mock gateway and the real client."""

from collections.abc import Generator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from mock_gateway.errors import GatewayError
from mock_gateway.model import Model
from mock_gateway.reply import Reply
from mock_gateway.request import ModelRequest
from mock_gateway.scripting import answer
from mock_gateway.testing import running_gateway

from dobby.contract import GatewayWrite
from dobby.services import Services
from evals.cases import Case, load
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


def maker(request: ModelRequest) -> Reply:
    """Makes what each case asks for, and says what is true."""
    if not request.wanted_schema:
        return Reply(text=program_for(_asked(request, "page_reference", "drawing")))
    return answer(request, **true_answer(_asked(request, "form")))


def careless_maker(request: ModelRequest) -> Reply:
    """Chooses every form as well as the other, and tells people nothing that they need then."""
    if not request.wanted_schema:
        return maker(request)
    said = true_answer(_asked(request, "form"))
    said["later"] = []
    return answer(request, **said)


def _asked(request: ModelRequest, *suites: str) -> Case:
    cases = [case for suite in suites for case in load(suite)]
    return next(case for case in cases if case.text("request") in request.last_user)


def true_answer(case: Case) -> dict[str, Any]:
    told = case.expect.get("told", {}).items()
    return {
        "why": "It is used there.",
        "form": case.expect["form"][0],
        "first": case.expect.get("first", ["Here it is"])[0],
        "blank": [group[0] for group in case.expect.get("blank", [])],
        "later": [{"moment": int(number), "says": right[0]} for number, right in told],
    }


def program_for(case: Case) -> str:
    """Calls, says and saves what the case wants, and would make nothing of use."""
    expect = case.expect
    fields = "".join(f'<input type="number" name="{one[0]}">' for one in expect.get("fields", []))
    words = " ".join(one[0].replace('"', "") for one in expect.get("has", []))
    saved = " ".join(f"it{ending}" for ending in expect.get("saves", []))
    return "\n".join(f"{name}({f'{fields} {words} {saved}'!r})" for name in expect["uses"])


def broken(request: ModelRequest) -> Reply:
    raise GatewayError(400, "This model is broken.")


@pytest.fixture(scope="session")
def eval_gateway() -> Generator[str]:
    models = [
        Model("test/judge", "Judge", "As good as its instructions.", judge),
        Model("test/useless-writer", "Useless writer", "Cannot write.", useless_writer),
        Model("test/learner", "Learner", "Suggests what to keep.", learner),
        Model("test/maker", "Maker", "Makes what serves.", maker),
        Model("test/careless-maker", "Careless maker", "Says nothing of use.", careless_maker),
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
