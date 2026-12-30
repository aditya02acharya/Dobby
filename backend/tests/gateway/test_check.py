"""The command a person runs to find out what works with their gateway and model."""

import pytest

from dobby.contract import GatewayWrite
from dobby.gateway.check import _answer, check
from dobby.gateway.types import Finish, ModelTurn, Usage
from dobby.services import Services


async def said_about(services: Services, model: str, gateway: str = "Mock") -> tuple[bool, str]:
    lines: list[str] = []
    fine = await check(services, gateway, model, lines.append)
    return fine, "\n".join(lines)


async def expect(
    services: Services, model: str, said: str, *, fine: bool, gateway: str = "Mock"
) -> None:
    result, lines = await said_about(services, model, gateway)
    assert said in lines, lines
    assert result is fine, lines


async def test_a_gateway_that_works_is_told_in_plain_words(
    services: Services, gateway_id: str
) -> None:
    fine, said = await said_about(services, "mock/plain")
    assert fine, said
    for expected in (
        "The gateway answers and lists",
        "works   A short answer: “Mock reply to: Count from one to five in words.”",
        "works   Streaming: the answer arrived in",
        "the gateway reports $",
        "works   Tool calling.",
        "works   Several tool calls in one step.",
        "works   Answers in a given JSON schema.",
        "Context window: 200,000 tokens.",
    ):
        assert expected in said, said
    assert "FAILED" not in said


async def test_the_demonstration_passes_its_own_check(services: Services, gateway_id: str) -> None:
    """Or trying it out under Setup would teach Dobby that it cannot use tools."""
    fine, said = await said_about(services, "demo/lead")
    assert fine, said
    assert "works   Tool calling." in said
    assert (await services.models.get(f"{gateway_id}/demo/lead")).tools.value is True


async def test_the_usual_model_is_checked_when_none_is_named(
    services: Services, gateway_id: str
) -> None:
    await expect(services, "", "Name a model of Mock with --model", fine=False, gateway="")
    settings = await services.preferences.get()
    usual = settings.model_copy(update={"default_model": f"{gateway_id}/mock/reasoning"})
    await services.preferences.put(usual, "test")
    await expect(services, "", "Checking mock/reasoning at Mock", fine=True, gateway="")


async def test_a_gateway_that_admits_only_its_own_clients_is_explained(
    services: Services, gateway_id: str
) -> None:
    fine, said = await said_about(services, "mock/unauthorized-client")
    assert not fine
    assert (
        "admits only programs it has approved, and it refused Dobby. Your key may be fine" in said
    )


@pytest.mark.parametrize(
    ("finish", "said"), [(Finish.LENGTH, "probably for thinking"), (Finish.STOP, "came back empty")]
)
def test_an_empty_answer_is_a_failure_with_a_reason(finish: Finish, said: str) -> None:
    turn = ModelTurn(
        text="", tool_calls=[], raw={}, finish=finish, usage=Usage(), model="m", provider=""
    )
    works, text = _answer(turn)
    assert (works, said in text) == (False, True), text


async def test_what_is_missing_is_said_without_calling_it_broken(
    services: Services, gateway_id: str
) -> None:
    no_usage = "note    Usage: the gateway reports no token counts"
    await expect(services, "mock/no-usage", no_usage, fine=True)
    await expect(services, "mock/unpriced", "No price is known, so costs are unknown", fine=True)
    await expect(services, "mock/no-tools", "FAILED  Tool calling: not available.", fine=False)


async def test_a_gateway_that_cannot_be_reached_is_the_first_thing_said(
    services: Services, gateway_id: str
) -> None:
    owner = (await services.people.everyone())[0]
    write = GatewayWrite(name="Away", preset="custom", base_url="http://127.0.0.1:9/v1")
    await services.gateways.add(write, owner)
    unreachable = "FAILED  Reaching the gateway: Dobby cannot reach Away"
    await expect(services, "any/model", unreachable, fine=False, gateway="Away")
    await expect(services, "any/model", 'Set up: "Mock", "Away"', fine=False, gateway="Nowhere")
