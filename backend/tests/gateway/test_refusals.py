"""Refusals in the words of real gateways, and what is made of them."""

import traceback
from typing import Any

import httpx2
import pytest

from dobby.contract import ModelEdit
from dobby.gateway.errors import (
    ContextOverflow,
    KeyRejected,
    ModelError,
    ModelInterrupted,
    ModelUnavailable,
)
from dobby.gateway.types import Finish
from dobby.services import Services
from dobby.store.tables import JobRow
from tests.support.clock import FakeClock

from .scripted import FINE, WEATHER, ScriptedGateway, ask, refusal, scripted_gateway, stream


@pytest.mark.parametrize(
    "answer",
    [
        httpx2.Response(413, text="<html><title>413 Request Entity Too Large</title></html>"),
        refusal(429, "Request too large on tokens per min: Limit 30000, Requested 41000."),
    ],
)
async def test_what_is_too_large_is_shortened_and_not_waited_for(
    gateway: ScriptedGateway, answer: httpx2.Response
) -> None:
    with pytest.raises(ContextOverflow) as error:
        await ask(gateway, answer)
    assert len(gateway.requests) == 1
    assert "<html>" not in error.value.message


@pytest.mark.parametrize(
    ("headers", "seconds"),
    [
        ({"retry-after": "nan"}, 1),
        ({"retry-after": "inf"}, 1),
        ({"retry-after": "7"}, 7),
        (
            {
                "retry-after": "Wed, 30 Dec 2026 09:00:20 GMT",
                "date": "Wed, 30 Dec 2026 09:00:00 GMT",
            },
            20,
        ),
        ({"retry-after": "Wed, 30 Dec 2026 09:00:20 GMT"}, 1),
    ],
)
async def test_the_wait_that_a_gateway_asks_for(
    gateway: ScriptedGateway, clock: FakeClock, headers: dict[str, str], seconds: float
) -> None:
    started = clock.monotonic()
    busy = httpx2.Response(429, headers=headers, json={"error": {"message": "Slow down"}})
    await ask(gateway, busy, stream(*FINE))
    assert seconds <= clock.monotonic() - started <= seconds + 1


async def test_an_answer_that_came_compressed_is_not_asked_for_again(
    gateway: ScriptedGateway, clock: FakeClock
) -> None:
    """The next one would be compressed too, and the model has worked for this one already."""
    packed = {"content-encoding": "gzip"}
    with pytest.raises(ModelError, match=r"^The gateway compresses .* turn compression off"):
        await ask(gateway, httpx2.Response(200, headers=packed))
    assert len(gateway.requests) == 1
    started = clock.monotonic()
    busy = httpx2.Response(429, headers=packed | {"retry-after": "40"})
    answer = await ask(gateway, busy, stream(*FINE))
    assert answer.text, "a refusal that passes is waited out, however its words arrive"
    assert clock.monotonic() - started >= 40
    with pytest.raises(ModelError, match=r"HTTP 400\. .* turn compression off"):
        await ask(gateway, httpx2.Response(400, headers=packed))


async def test_a_wait_without_end_is_shortened_to_a_day(gateway: ScriptedGateway) -> None:
    busy = httpx2.Response(429, headers={"retry-after": "1e300"}, json={"error": {"message": "No"}})
    with pytest.raises(ModelUnavailable) as error:
        await ask(gateway, busy)
    assert error.value.retry_after == 86_400


async def test_only_the_guess_that_helped_is_remembered(
    services: Services, gateway: ScriptedGateway
) -> None:
    """Some gateways say only that no provider takes these parameters, and not which."""

    def respond(body: dict[str, Any]) -> httpx2.Response:
        if "reasoning_effort" in body:
            return refusal(404, "No endpoints found that can handle the requested parameters.")
        return stream(*FINE)

    settings = {"temperature": 0.2, "reasoning_effort": "low"}
    await ask(gateway, respond, **settings)
    assert len(gateway.requests) == 3
    await ask(gateway, respond, **settings)
    assert len(gateway.requests) == 4  # it knew what to leave out
    assert gateway.requests[-1]["temperature"] == 0.2


async def test_a_key_that_a_gateway_repeats_is_not_shown(services: Services, job: JobRow) -> None:
    key = "sk-very-secret-0123456789"
    gateway = await scripted_gateway(services, job.id, key=key)
    with pytest.raises(Exception, match="did not accept the key") as error:
        await ask(gateway, refusal(401, f"Invalid key: {key}"))
    assert key not in str(error.value)
    [shown] = await services.gateways.all()
    assert "[key]" in shown.status_detail


async def test_a_tool_that_cannot_be_forced_through_responses_is_offered(
    services: Services, gateway: ScriptedGateway
) -> None:
    owner = (await services.people.everyone())[0]
    await services.models.edit(gateway.model_ref, ModelEdit(wire="responses"), owner)

    def respond(body: dict[str, Any]) -> httpx2.Response:
        if body.get("tool_choice") == "required":
            return refusal(400, "tool_choice 'required' is not supported")
        done = {"status": "completed", "output": [], "usage": {"input_tokens": 1}}
        return stream({"type": "response.completed", "response": done})

    await ask(gateway, respond, tools=[WEATHER], tool_choice="required")
    assert "tool_choice" not in gateway.requests[-1]


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        ({"status": "failed", "error": None}, ModelInterrupted),
        ({"status": "cancelled"}, ModelInterrupted),
        ({"status": "incomplete", "incomplete_details": None}, Finish.LENGTH),
        ({"status": "incomplete", "incomplete_details": {"reason": "new"}}, Finish.LENGTH),
    ],
)
async def test_a_response_that_was_not_completed_says_so(
    services: Services,
    gateway: ScriptedGateway,
    response: dict[str, Any],
    expected: Finish | type[Exception],
) -> None:
    owner = (await services.people.everyone())[0]
    await services.models.edit(gateway.model_ref, ModelEdit(wire="responses"), owner)
    counts = {"input_tokens": 5, "output_tokens": 5}
    answer = stream(
        {"type": "response.output_text.delta", "delta": "Half"},
        {"type": "response.done", "response": response | {"usage": counts}},
    )
    if isinstance(expected, Finish):
        assert (await ask(gateway, answer)).finish == expected
    else:
        with pytest.raises(expected):
            await ask(gateway, answer)


async def test_openrouter_is_told_not_to_cut_and_not_to_share(
    services: Services, job: JobRow
) -> None:
    gateway = await scripted_gateway(services, job.id, preset="openrouter", key="k" * 20)
    await ask(gateway, stream(*FINE), tools=[WEATHER])
    sent = gateway.requests[-1]
    assert sent["provider"] == {"data_collection": "deny", "require_parameters": True}
    assert sent["plugins"] == [{"id": "context-compression", "enabled": False}]


async def test_a_repeated_key_is_hidden_where_the_answer_was_cut_and_in_the_log(
    services: Services, job: JobRow
) -> None:
    key = "0123456789abcdef" * 8
    gateway = await scripted_gateway(services, job.id, key=key)
    for said in (f"No such key: {key}", f"{'x' * 250} {key}"):
        with pytest.raises(KeyRejected) as error:
            await ask(gateway, httpx2.Response(401, json={"error": said}))
        assert "[key]" in error.value.message
        trace = "".join(traceback.format_exception(error.value))
        assert key[:12] not in error.value.message + trace


async def test_a_gateway_that_sends_on_elsewhere_is_explained(gateway: ScriptedGateway) -> None:
    moved = httpx2.Response(307, headers={"location": "https://new.example/v1/chat/completions"})
    with pytest.raises(ModelError, match=r"sends on to https://new\.example.* does not follow"):
        await ask(gateway, moved)
    assert len(gateway.requests) == 1


async def test_a_wrong_key_of_azure_is_not_taken_for_one_that_is_missing(
    gateway: ScriptedGateway,
) -> None:
    said = "Access denied due to invalid subscription key or wrong API endpoint."
    with pytest.raises(KeyRejected, match="did not accept the key"):
        await ask(gateway, refusal(401, said))
