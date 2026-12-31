"""Claude in the Messages format, against an imitation that checks what comes back to it."""

import json
import random
from collections.abc import Awaitable, Callable, Iterator
from decimal import Decimal
from typing import Any

import httpx2
import pytest
from mock_gateway.providers.anthropic import KEY, OLDER, SIMPLE, THINKER, THOUGHT, Anthropic
from pydantic import BaseModel

from dobby.contract import Gateway, SpendEntry
from dobby.core.errors import DobbyError
from dobby.gateway.errors import (
    KeyRejected,
    ModelInterrupted,
    ModelUnavailable,
)
from dobby.gateway.facts import Field
from dobby.gateway.messages import MessagesReader
from dobby.gateway.types import Finish
from dobby.services import Services
from dobby.store.tables import JobRow

from .conftest import MakeCall
from .imitations import WEATHER, add, priced, serving, work
from .scripted import ask, refusal, scripted_gateway, stream


@pytest.fixture
def provider() -> Iterator[tuple[Anthropic, str]]:
    imitation = Anthropic()
    with serving(imitation.app()) as url:
        yield imitation, url


@pytest.fixture
async def claude(services: Services, provider: tuple[Anthropic, str]) -> Gateway:
    gateway = await add(services, "Claude", provider[1], "anthropic", api_key=KEY)
    assert gateway.status == "ok", gateway.status_detail
    return gateway


async def test_the_list_tells_what_each_model_can_do(services: Services, claude: Gateway) -> None:
    models = {model.model_id: model for model in await services.models.find(gateway_id=claude.id)}
    thinker = models[THINKER]
    assert (thinker.name, thinker.wire, thinker.family) == (
        "Claude Mock Thinker",
        "messages",
        "anthropic",
    )
    assert (thinker.reasoning.value, thinker.vision.value) == (True, True)
    assert (thinker.structured_output.value, thinker.context_tokens) == (True, 200_000)
    assert models[SIMPLE].reasoning.value is False


@pytest.mark.parametrize("model", [THINKER, OLDER, SIMPLE])
async def test_a_job_works_for_several_steps_and_is_cached(
    services: Services,
    claude: Gateway,
    provider: tuple[Anthropic, str],
    make_call: MakeCall,
    ledger: Callable[[], Awaitable[list[SpendEntry]]],
    model: str,
) -> None:
    ref = await priced(services, claude, model)
    turns = await work(services, make_call, ref)
    assert [len(turn.tool_calls) for turn in turns] == [2, 2, 0, 0]
    assert turns[-1].finish == Finish.STOP
    assert not any(turn.notes for turn in turns), "nothing had to be tried twice"
    imitation = provider[0]
    assert len(imitation.requests) == 4
    if model != SIMPLE:
        assert turns[0].reasoning == THOUGHT
        assert "signature" in json.dumps(imitation.requests[-1].body["messages"])
    assert not imitation.dropped, "newer models drop thinking when anything before it has changed"

    first, *later = [turn.usage for turn in turns]
    assert first.cached_tokens == 0
    assert first.cache_write_tokens > 0
    for before, usage in zip(turns, later, strict=False):
        written = before.usage.cached_tokens + before.usage.cache_write_tokens
        assert usage.cached_tokens == written, "everything that was the same was read from cache"
    entries = await ledger()
    assert sum(entry.actual_usd or 0 for entry in entries) == sum(
        (usage.input_tokens - usage.cached_tokens - usage.cache_write_tokens) * Decimal("0.000004")
        + usage.cache_write_tokens * Decimal("0.000005")
        + usage.cached_tokens * Decimal("0.000001")
        + usage.output_tokens * Decimal("0.00002")
        for usage in (turn.usage for turn in turns)
    )


async def test_thoughts_are_kept_out_where_the_setting_is_not_known(
    services: Services, job: JobRow
) -> None:
    """Some platforms do not know the setting that lets the provider drop thoughts by itself."""
    gateway = await scripted_gateway(services, job.id, preset="anthropic", key=KEY)
    thought = {"type": "thinking", "thinking": "Hm.", "signature": "s"}
    call = {"type": "tool_use", "id": "toolu_1", "name": "get_weather", "input": {"city": "Oslo"}}
    first = {"type": "message", "content": [thought, call], "stop_reason": "tool_use"}
    fine = {"type": "message", "content": [{"type": "text", "text": "Fine."}]}
    used = {"usage": {"input_tokens": 5, "output_tokens": 5}}
    refusal = {
        "type": "invalid_request_error",
        "message": "Unexpected value(s) `thinking-binding-controls-2026-08-01` for the "
        "`anthropic-beta` header.",
    }
    gateway.answers = [
        httpx2.Response(200, json=first | used),
        httpx2.Response(400, json={"type": "error", "error": refusal}),
        httpx2.Response(200, json=fine | used | {"stop_reason": "end_turn"}),
    ]
    turn = await gateway.client.complete(gateway.call(tools=[WEATHER]))
    said = [
        {"role": "user", "content": "Go on"},
        turn.raw,
        {"role": "tool", "tool_call_id": "toolu_1", "content": "Rain"},
    ]
    assert (await gateway.client.complete(gateway.call(messages=said, tools=[WEATHER]))).text
    asked, again = gateway.requests[1:]
    assert asked["messages"][1]["content"][0] == thought
    assert asked["thinking"]["block_binding"] == {"prefix_mismatch_behavior": "drop_block"}
    assert [block["type"] for block in again["messages"][1]["content"]] == ["tool_use"]
    assert "thinking" not in again


async def test_thinking_that_no_longer_fits_is_left_out_whichever_api_says_so(
    services: Services, job: JobRow
) -> None:
    gateway = await scripted_gateway(services, job.id, preset="custom")
    details = [{"type": "reasoning.encrypted", "data": "sealed"}]
    raw = {"role": "assistant", "content": "Rain.", "reasoning_details": details}
    raw["dobby"] = {"author": gateway.call().model_ref}
    refusal = {"message": "messages.1: this thinking is bound to a different conversation"}
    fine = {"message": {"role": "assistant", "content": "Fine."}, "finish_reason": "stop"}
    used = {"usage": {"prompt_tokens": 5, "completion_tokens": 5}}
    gateway.answers = [
        httpx2.Response(400, json={"error": refusal}),
        httpx2.Response(200, json={"choices": [fine]} | used),
    ]
    said = [{"role": "user", "content": "Go on"}, raw, {"role": "user", "content": "And now?"}]
    assert (await gateway.client.complete(gateway.call(messages=said))).text == "Fine."
    asked, again = gateway.requests
    assert asked["messages"][-2]["reasoning_details"] == details
    assert "reasoning_details" not in again["messages"][-2]


async def test_what_another_model_said_is_translated(
    services: Services, claude: Gateway, provider: tuple[Anthropic, str], make_call: MakeCall
) -> None:
    ref = await priced(services, claude, THINKER)
    function = {"name": "get_weather", "arguments": '{"city": "Oslo"}'}
    image = {"type": "image_url", "image_url": {"url": "data:image/png;base64,aGk="}}
    call = {"id": "functions.get_weather:0", "type": "function", "function": function}
    messages = [
        {"role": "user", "content": [{"type": "text", "text": "Look"}, image]},
        {
            "role": "assistant",
            "content": "  ",
            "tool_calls": [call],
            "reasoning_content": "mine",
            "dobby": {"author": "gtw_other/model"},
        },
        {"role": "tool", "tool_call_id": call["id"], "content": [image]},
        {"role": "user", "content": [{"type": "text", "text": "And now?"}, image]},
    ]
    turn = await services.model_client.complete(
        make_call("", model_ref=ref, messages=messages, tools=[WEATHER])
    )
    assert turn.finish == Finish.STOP
    first, said, result = provider[0].requests[-1].body["messages"]
    assert first["content"][1]["source"] == {
        "type": "base64",
        "media_type": "image/png",
        "data": "aGk=",
    }
    [use] = said["content"]
    assert (use["id"].isalnum(), use["input"]) == (True, {"city": "Oslo"})
    assert [block["type"] for block in result["content"]] == ["tool_result", "text", "image"]
    assert result["content"][0]["tool_use_id"] == use["id"]


async def test_a_call_without_arguments_keeps_the_thought_before_it(
    services: Services, job: JobRow
) -> None:
    """The provider streams nothing at all for the arguments of a tool that takes none."""
    gateway = await scripted_gateway(services, job.id, preset="anthropic", key=KEY)
    whole = json.loads(json.dumps(EVENTS))
    whole[6]["delta"]["partial_json"] = ""
    turn = await ask(gateway, stream(*whole, done=False), tools=[WEATHER])
    assert turn.tool_calls[0].arguments == {}
    kept = [block["type"] for block in turn.raw["dobby"]["items"]]
    assert kept == ["thinking", "tool_use"]


async def test_a_replaced_id_is_the_same_in_the_call_and_in_its_result(
    services: Services, job: JobRow
) -> None:
    gateway = await scripted_gateway(services, job.id, preset="anthropic", key=KEY)
    whole = json.loads(json.dumps(EVENTS))
    whole[5]["content_block"]["id"] = ""
    turn = await ask(gateway, stream(*whole, done=False), tools=[WEATHER])
    result = {"role": "tool", "tool_call_id": turn.tool_calls[0].id, "content": "Rain"}
    messages = [{"role": "user", "content": "Go on"}, turn.raw, result]
    await ask(gateway, stream(*whole, done=False), tools=[WEATHER], messages=messages)
    _, said, answer = gateway.requests[-1]["messages"]
    assert said["content"][-1]["id"] == answer["content"][0]["tool_use_id"]


async def test_thinking_that_is_refused_is_not_asked_for_again(
    services: Services, job: JobRow
) -> None:
    gateway = await scripted_gateway(services, job.id, preset="anthropic", key=KEY)
    whole = stream(*EVENTS, done=False)
    turn = await ask(gateway, whole, tools=[WEATHER])
    result = {"role": "tool", "tool_call_id": "t", "content": "Rain"}
    messages = [{"role": "user", "content": "Go on"}, turn.raw, result]
    no = refusal(400, "adaptive thinking is not supported on this model")
    assert await ask(gateway, no, whole, tools=[WEATHER], messages=messages)
    assert "thinking" not in gateway.requests[-1]


class Book(BaseModel):
    title: str
    pages: int


class Notes(BaseModel):
    by_name: dict[str, str]  # free keys, which no strict schema can express


@pytest.mark.parametrize(
    ("schema", "model", "rung"),
    [(Book, THINKER, "strict"), (Notes, OLDER, "tool"), (Notes, THINKER, "prompt")],
)
async def test_answers_in_a_given_shape(
    services: Services,
    claude: Gateway,
    make_call: MakeCall,
    schema: type[BaseModel],
    model: str,
    rung: str,
) -> None:
    ref = await priced(services, claude, model)
    if rung == "prompt":
        # Its scripted answer to a question without a schema is no JSON, so ask for the attempt.
        with pytest.raises(DobbyError, match="did not give a usable answer"):
            await services.model_client.structured_answer(make_call("", model_ref=ref), schema)
        return
    await services.models.record_probe(ref, {Field.TOOLS: True}, [])
    answer = await services.model_client.structured_answer(make_call("", model_ref=ref), schema)
    assert (answer.rung, answer.repaired) == (rung, False)


@pytest.mark.parametrize(
    ("model", "finish"),
    [
        ("claude-mock-refuses", Finish.REFUSAL),
        ("claude-mock-full", Finish.LENGTH),
        ("claude-mock-misfit", Finish.LENGTH),
    ],
)
async def test_unusual_ends_have_their_meaning(
    services: Services, claude: Gateway, make_call: MakeCall, model: str, finish: Finish
) -> None:
    ref = await priced(services, claude, model)
    turn = await services.model_client.complete(make_call("", model_ref=ref))
    assert turn.finish == finish
    assert turn.tool_calls == []


async def test_failures_are_told_apart(
    services: Services, claude: Gateway, provider: tuple[Anthropic, str], make_call: MakeCall
) -> None:
    async def fails(model: str) -> Exception:
        ref = await priced(services, claude, model)
        with pytest.raises(DobbyError) as error:
            await services.model_client.complete(make_call("", model_ref=ref))
        return error.value

    assert isinstance(await fails("claude-mock-overloaded"), ModelUnavailable)
    broken = await fails("claude-mock-breaks")
    assert isinstance(broken, ModelInterrupted)
    assert broken.partial == "The beginning of an answer"
    assert "model: no-such-model" in str(await fails("no-such-model"))

    wrong = await add(services, "Wrong", provider[1], "anthropic", api_key="sk-ant-api03-wrong")
    assert wrong.status == "error"
    assert "did not accept the key" in wrong.status_detail
    assert "sk-ant-api03-wrong" not in wrong.status_detail


@pytest.mark.parametrize(
    ("status", "said", "error"),
    [
        (400, "Your credit balance is too low to access the Anthropic API.", "no credit left"),
        (400, "prompt is too long: 210000 tokens > 200000 maximum", "too long for"),
        (401, "invalid x-api-key", "did not accept the key"),
        (403, "Your API key does not have permission to use the specified resource.", "may not"),
    ],
)
async def test_refusals_in_the_words_of_the_provider(
    services: Services, job: JobRow, status: int, said: str, error: str
) -> None:
    gateway = await scripted_gateway(services, job.id, preset="anthropic", key=KEY)
    body = {"type": "error", "error": {"type": "x_error", "message": said}, "request_id": "r"}
    gateway.answers = [httpx2.Response(status, json=body)]
    with pytest.raises(DobbyError, match=error):
        await gateway.client.complete(gateway.call())


async def test_the_moment_a_limit_starts_anew_is_understood(
    services: Services, job: JobRow
) -> None:
    gateway = await scripted_gateway(services, job.id, preset="anthropic", key=KEY)
    headers = {
        "date": "Wed, 30 Dec 2026 09:00:00 GMT",
        "anthropic-ratelimit-requests-remaining": "12",
        "anthropic-ratelimit-requests-reset": "2026-12-30T09:30:00Z",
        "anthropic-ratelimit-input-tokens-remaining": "0",
        "anthropic-ratelimit-input-tokens-reset": "2026-12-30T09:02:00Z",
    }
    body = {"type": "error", "error": {"type": "rate_limit_error", "message": "Slow down"}}
    gateway.answers = [httpx2.Response(429, json=body, headers=headers)]
    with pytest.raises(ModelUnavailable) as error:
        await gateway.client.complete(gateway.call())
    assert error.value.retry_after == 120


async def test_a_refused_key_is_an_error_a_person_can_act_on(
    services: Services, job: JobRow
) -> None:
    gateway = await scripted_gateway(services, job.id, preset="anthropic", key="sk-ant-secret-1")
    error = {"type": "authentication_error", "message": "invalid x-api-key: sk-ant-secret-1"}
    gateway.answers = [httpx2.Response(401, json={"type": "error", "error": error})]
    with pytest.raises(KeyRejected) as refused:
        await gateway.client.complete(gateway.call())
    assert "sk-ant-secret-1" not in str(refused.value)


EVENTS: list[dict[str, Any]] = [
    {"type": "message_start", "message": {"id": "m", "model": "c", "usage": {"input_tokens": 9}}},
    {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking"}},
    {
        "type": "content_block_delta",
        "index": 0,
        "delta": {"type": "thinking_delta", "thinking": "Hm"},
    },
    {
        "type": "content_block_delta",
        "index": 0,
        "delta": {"type": "signature_delta", "signature": "s"},
    },
    {"type": "content_block_stop", "index": 0},
    {
        "type": "content_block_start",
        "index": 1,
        "content_block": {"type": "tool_use", "id": "t", "name": "get_weather", "input": {}},
    },
    {
        "type": "content_block_delta",
        "index": 1,
        "delta": {"type": "input_json_delta", "partial_json": '{"city": "Oslo"}'},
    },
    {
        "type": "message_delta",
        "delta": {"stop_reason": "tool_use"},
        "usage": {"output_tokens": 7, "cache_read_input_tokens": 3},
    },
    {"type": "message_stop"},
]
ODD = [None, 3, -1, True, "x", [], {}, [None], {"type": 7}, 2**40, "\ud83d", {"type": "text"}]


def test_whatever_arrives_the_reader_goes_on() -> None:
    whole = read(EVENTS)
    assert (whole.finish, whole.usage.input_tokens, whole.usage.cached_tokens) == (
        "tool_use",
        12,
        3,
    )
    assert whole.items[0] == {"type": "thinking", "thinking": "Hm", "signature": "s"}
    assert whole.items[1]["input"] == {"city": "Oslo"}
    chance = random.Random(7)
    for _ in range(3_000):
        events = json.loads(json.dumps(EVENTS))
        for _ in range(chance.randint(1, 4)):
            spoil(events, chance)
        read([event for event in events if isinstance(event, dict)])


def read(events: list[dict[str, Any]]) -> Any:
    reader = MessagesReader()
    for event in events:
        reader.feed(event)
    return reader.close()


def spoil(events: list[Any], chance: random.Random) -> None:
    """Change one value somewhere, or lose, repeat or move an event."""
    match chance.randint(0, 5):
        case 0:
            events.pop(chance.randrange(len(events)))
        case 1:
            events.insert(chance.randrange(len(events)), chance.choice(events))
        case _:
            place: Any = events
            while True:
                keys = list(place) if isinstance(place, dict) else list(range(len(place)))
                key = chance.choice(keys)
                if chance.random() < 0.4 or not isinstance(place[key], (dict, list)):
                    break
                if not place[key]:
                    break
                place = place[key]
            place[key] = chance.choice(ODD)


async def test_writing_to_the_cache_has_its_own_price(
    services: Services,
    provider: tuple[Anthropic, str],
    make_call: MakeCall,
    ledger: Callable[[], Awaitable[list[SpendEntry]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entry = {
        "litellm_provider": "anthropic",
        "input_cost_per_token": 4e-06,
        "output_cost_per_token": 2e-05,
        "cache_read_input_token_cost": 2e-07,
        "cache_creation_input_token_cost": 5e-06,
    }

    async def price_list(_: str) -> Any:
        return {SIMPLE: entry}

    monkeypatch.setattr(services.transport, "get_public", price_list)
    gateway = await add(services, "Claude", provider[1], "anthropic", api_key=KEY)
    turns = await work(services, make_call, f"{gateway.id}/{SIMPLE}", steps=3)
    expected = Decimal(0)
    for usage in (turn.usage for turn in turns):
        assert usage.cache_write_tokens > 0
        fresh = usage.input_tokens - usage.cached_tokens - usage.cache_write_tokens
        expected += fresh * Decimal("0.000004") + usage.output_tokens * Decimal("0.00002")
        expected += usage.cached_tokens * Decimal("0.0000002")
        expected += usage.cache_write_tokens * Decimal("0.000005")
    assert sum(each.actual_usd or 0 for each in await ledger()) == expected


async def test_a_damaged_stream_is_an_answer_or_an_error_with_words(
    services: Services, job: JobRow
) -> None:
    gateway = await scripted_gateway(services, job.id, preset="anthropic", key=KEY)
    whole = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in EVENTS).encode()
    chance = random.Random(11)
    said = []
    for _ in range(80):
        content = bytearray(whole)
        for _ in range(chance.randint(1, 5)):
            at = chance.randrange(len(content))
            if chance.random() < 0.5:
                content[at] = chance.randrange(256)
            else:
                del content[at : at + chance.randint(1, 60)]
        headers = {"content-type": "text/event-stream"}
        gateway.answers = [httpx2.Response(200, headers=headers, content=bytes(content))]
        try:
            await gateway.client.complete(gateway.call(tools=[WEATHER]))
        except DobbyError as error:  # and nothing else gets out
            said.append(error.message)
    assert said
    assert all(said)
