"""Answers as they arrive from gateways that are careless, broken or hostile."""

import json
from collections.abc import AsyncIterator
from typing import Any

import httpx2
import pytest

from dobby.gateway.errors import ModelInterrupted, ModelUnavailable
from dobby.gateway.types import Finish
from dobby.services import Services

from .scripted import (
    FINE,
    TIME,
    WEATHER,
    ScriptedGateway,
    ask,
    delta,
    ledger,
    piece,
    stream,
    usage,
)


@pytest.mark.parametrize("finish", ["error", "network_error", "abort", "malformed_function_call"])
async def test_a_finish_that_means_trouble_is_not_an_answer(
    gateway: ScriptedGateway, finish: str
) -> None:
    with pytest.raises(ModelInterrupted) as error:
        await ask(gateway, stream(delta(content="Half"), delta(finish), usage()))
    assert error.value.partial == "Half"


async def test_usage_in_every_piece_does_not_make_a_broken_answer_whole(
    gateway: ScriptedGateway,
) -> None:
    begun = delta(content="Half of") | {"usage": {"prompt_tokens": 9, "completion_tokens": 2}}
    with pytest.raises(ModelInterrupted):
        await ask(gateway, stream(begun, done=False))


async def test_an_answer_without_a_finish_is_whole_when_its_usage_came_last(
    gateway: ScriptedGateway,
) -> None:
    assert (await ask(gateway, stream(delta(content="Fine."), usage()))).text == "Fine."


async def test_a_stream_that_only_says_done_is_an_answer_with_unknown_usage(
    services: Services, gateway: ScriptedGateway
) -> None:
    turn = await ask(gateway, stream(delta(content="Fine.")))
    assert (turn.text, turn.finish, turn.usage.reported) == ("Fine.", Finish.STOP, False)
    (entry,) = await ledger(services, gateway)
    assert entry.basis == "unknown"


async def test_whole_tool_calls_and_done_are_an_answer(gateway: ScriptedGateway) -> None:
    pieces = [piece("get_weather", '{"city":', id="a", index=0), piece("", ' "Oslo"}', index=0)]
    turn = await ask(gateway, stream(*pieces), tools=[WEATHER])
    assert [(call.name, call.arguments) for call in turn.tool_calls] == [
        ("get_weather", {"city": "Oslo"})
    ]


@pytest.mark.parametrize(
    ("pieces", "done", "error"),
    [
        ([delta(content="Half")], False, ModelInterrupted),  # cut off before it was over
        ([piece("get_weather", '{"city": "Os', id="a", index=0)], True, ModelInterrupted),
        ([], True, ModelUnavailable),  # over, and nothing was said: asked again, in vain
        ([delta(content="   ")], True, ModelInterrupted),
    ],
)
async def test_done_alone_does_not_make_half_an_answer_whole(
    gateway: ScriptedGateway, pieces: list[dict[str, Any]], done: bool, error: type[Exception]
) -> None:
    with pytest.raises(error):
        await ask(gateway, stream(*pieces, done=done), tools=[WEATHER])


@pytest.mark.parametrize("content_type", ["text/plain", ""])
async def test_done_counts_in_a_stream_that_is_not_announced(
    gateway: ScriptedGateway, content_type: str
) -> None:
    headers = {"content-type": content_type} if content_type else {}
    said = stream(delta(content="Fine.")).content
    assert (await ask(gateway, httpx2.Response(200, headers=headers, content=said))).text == "Fine."
    cut = stream(delta(content="Fine."), done=False).content
    with pytest.raises(ModelInterrupted):
        await ask(gateway, httpx2.Response(200, headers=headers, content=cut))


@pytest.mark.parametrize(
    ("finish", "expected"),
    [
        ("SAFETY", Finish.CONTENT_FILTER),
        ("model_length", Finish.LENGTH),
        ("eos", Finish.STOP),
        ({"strange": 1}, Finish.STOP),
    ],
)
async def test_other_words_for_a_finish_are_understood(
    gateway: ScriptedGateway, finish: Any, expected: Finish
) -> None:
    turn = await ask(gateway, stream(delta(content="Some"), delta(finish), usage()))
    assert turn.finish == expected


@pytest.mark.parametrize(
    "strange",
    [
        {"choices": [{"delta": "text"}]},
        {"choices": {"0": {}}},
        delta(content=5, refusal={"no": 1}, reasoning=["a"], reasoning_details=["b"]),
        delta(tool_calls={"a": 1}),
        delta(tool_calls=[None]),
        [1, 2],
    ],
)
async def test_pieces_of_the_wrong_form_are_passed_over(
    gateway: ScriptedGateway, strange: object
) -> None:
    turn = await ask(gateway, stream(strange, *FINE))
    assert (turn.text, turn.tool_calls) == ("Fine.", [])


async def test_a_connection_that_breaks_is_an_interruption(gateway: ScriptedGateway) -> None:
    async def broken() -> AsyncIterator[bytes]:
        yield f"data: {json.dumps(delta(content='Half'))}\n\n".encode()
        raise httpx2.ReadError("reset by peer")

    def respond(_: dict[str, Any]) -> httpx2.Response:
        headers = {"content-type": "text/event-stream"}
        return httpx2.Response(200, headers=headers, content=broken())

    with pytest.raises(ModelInterrupted, match="reset by peer"):
        await ask(gateway, respond)


@pytest.mark.parametrize("content_type", ["text/plain", "application/json", ""])
async def test_a_stream_that_is_not_announced_is_read_all_the_same(
    gateway: ScriptedGateway, content_type: str
) -> None:
    headers = {"content-type": content_type} if content_type else {}
    answer = httpx2.Response(200, headers=headers, content=stream(*FINE).content)
    assert (await ask(gateway, answer)).text == "Fine."


async def test_whole_calls_without_ids_are_kept_apart(gateway: ScriptedGateway) -> None:
    pieces = [piece("get_weather", '{"city": "Oslo"}', index=0), piece("get_time", "{}", index=0)]
    same = [piece("get_weather", '{"city": "Rome"}'), piece("get_weather", '{"city": "Bonn"}')]
    turn = await ask(gateway, stream(*pieces, *same, delta("stop")), tools=[WEATHER, TIME])
    made = [(call.name, call.arguments.get("city"), call.error) for call in turn.tool_calls]
    assert made == [
        ("get_weather", "Oslo", None),
        ("get_time", None, None),
        ("get_weather", "Rome", None),
        ("get_weather", "Bonn", None),
    ]


async def test_a_name_repeated_in_every_piece_does_not_split_the_call(
    gateway: ScriptedGateway,
) -> None:
    pieces = [piece("get_weather", '{"city"'), piece("get_weather", ': "Oslo"}')]
    turn = await ask(gateway, stream(*pieces, delta("tool_calls")), tools=[WEATHER])
    assert [call.arguments for call in turn.tool_calls] == [{"city": "Oslo"}]


async def test_ids_we_make_are_new_in_every_turn(gateway: ScriptedGateway) -> None:
    answer = stream(piece("get_weather", "{}"), delta("tool_calls"))
    ids = {(await ask(gateway, answer, tools=[WEATHER])).tool_calls[0].id for _ in range(5)}
    assert len(ids) == 5
    assert all(len(each) == 9 and each.isalnum() for each in ids)


@pytest.mark.parametrize(
    ("arguments", "reason"),
    [
        ('{"city": NaN}', "NaN is not a number"),
        ('{"city": ' + "[" * 100_000, "nested too deeply"),
        ('{"city": ' + "[" * 500 + "]" * 500 + "}", "nested too deeply"),
    ],
)
async def test_arguments_that_could_not_be_stored_are_a_mistake_of_the_model(
    gateway: ScriptedGateway, arguments: str, reason: str
) -> None:
    turn = await ask(
        gateway, stream(piece("get_weather", arguments), delta("stop")), tools=[WEATHER]
    )
    assert reason in (turn.tool_calls[0].error or "")


async def test_arguments_that_only_we_can_read_go_back_in_good_order(
    gateway: ScriptedGateway,
) -> None:
    answer = stream(piece("get_weather", '{"city": "Os\nlo"}', id="a"), delta("tool_calls"))
    turn = await ask(gateway, answer, tools=[WEATHER])
    result = {"role": "tool", "tool_call_id": "a", "content": "sunny"}
    messages = [*gateway.call().messages, turn.raw, result]
    await ask(gateway, stream(*FINE), tools=[WEATHER], messages=messages)
    [sent] = gateway.requests[-1]["messages"][1]["tool_calls"]
    assert json.loads(sent["function"]["arguments"]) == {"city": "Os\nlo"}


async def test_thinking_without_its_first_tag_is_not_the_answer(gateway: ScriptedGateway) -> None:
    turn = await ask(gateway, stream(delta(content="Hm.\n</think>\n\nHello."), delta("stop")))
    assert (turn.text, turn.reasoning) == ("Hello.", "Hm.")


async def test_half_a_tag_is_never_shown(gateway: ScriptedGateway) -> None:
    shown: list[str] = []

    async def show(text: str) -> None:
        shown.append(text)

    pieces = [delta(content=part) for part in ("<", "think", ">Hm.", "</think>", "Hello.")]
    gateway.answers = [stream(*pieces, delta("stop"))]
    await gateway.client.complete(gateway.call(), show)
    assert shown == ["Hello."]
