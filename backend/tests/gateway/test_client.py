import asyncio
import json
from collections.abc import Awaitable, Callable
from decimal import Decimal
from typing import Any

import pytest

from dobby.budget.errors import BudgetExceeded, PriceUnknown
from dobby.contract import CostBasis, ModelEdit, SpendEntry, SpendPurpose
from dobby.core.errors import DobbyError
from dobby.gateway.errors import (
    ClientNotAllowed,
    ContentRefused,
    ContextOverflow,
    ImagesUnsupported,
    ModelInterrupted,
    ModelNotAllowed,
    ModelUnavailable,
    PaymentRequired,
)
from dobby.gateway.types import Finish, ToolSpec
from dobby.services import Services
from dobby.store.tables import JobRow
from tests.support.clock import FakeClock

from .conftest import MakeCall

type Ledger = Callable[[], Awaitable[list[SpendEntry]]]


def tool(name: str) -> ToolSpec:
    schema = {
        "type": "object",
        "properties": {"city": {"type": "string"}},
        "required": ["city"],
    }
    return ToolSpec(name, f"Does {name}.", schema)


WEATHER, TIME = tool("get_weather"), tool("get_time")
IMAGE = {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}


async def answer_tools(services: Services, call: Any, turn: Any) -> Any:
    """The next turn, after every tool call got a result."""
    results = [
        {"role": "tool", "tool_call_id": made.id, "content": f"{made.name}: sunny"}
        for made in turn.tool_calls
    ]
    call.messages = [*call.messages, turn.raw, *results]
    return await services.model_client.complete(call)


async def test_an_answer_arrives_in_pieces_and_is_paid_for(
    services: Services, make_call: MakeCall, ledger: Ledger, job: JobRow
) -> None:
    seen: list[str] = []

    async def show(text: str) -> None:
        seen.append(text)

    turn = await services.model_client.complete(make_call("mock/plain", "Hello there"), show)

    assert (turn.text, turn.finish) == ("Mock reply to: Hello there", Finish.STOP)
    assert (turn.model, turn.provider, turn.notes) == ("mock/plain", "Mock", ())
    assert seen[-1] == turn.text
    assert len(seen) > 1
    assert all(turn.text.startswith(text) for text in seen)
    [entry] = await ledger()
    assert (entry.basis, entry.settled) == (CostBasis.REPORTED, True)
    assert entry.actual_usd == turn.usage.cost_usd
    assert entry.actual_usd is not None
    assert 0 < entry.actual_usd < entry.reserved_usd
    events = await services.events.read(job_id=job.id)
    assert [event.type for event in events] == ["spend", "model.called"]


async def test_a_job_keeps_a_record_of_what_its_calls_were_made_from(
    services: Services, make_call: MakeCall, job: JobRow
) -> None:
    """Whichever way it is asked, and whoever asks: nobody else has to think of it."""
    cite, look = (services.prompts.render(f"tool.{name}") for name in ("cite", "look_at"))
    await services.model_client.complete(make_call("mock/plain", prompts=(cite,)))
    await services.model_client.complete(make_call("mock/plain", prompts=(look,), job_id=None))
    async with services.database.session() as session:
        stored = await session.get_one(JobRow, job.id)
    assert stored.prompt_versions == {cite.name: cite.version}


@pytest.mark.parametrize(
    "model", ["mock/plain", "mock/faulty-index", "mock/missing-index", "mock/repeated-ids"]
)
async def test_parallel_tool_calls_survive_every_way_of_numbering_them(
    services: Services, make_call: MakeCall, model: str
) -> None:
    call = make_call(model, "Call get_weather and get_time", tools=[WEATHER, TIME])
    turn = await services.model_client.complete(call)
    assert turn.finish == Finish.TOOL_CALLS
    assert [made.name for made in turn.tool_calls] == ["get_weather", "get_time"]
    assert all(made.error is None and "city" in made.arguments for made in turn.tool_calls)
    assert len({made.id for made in turn.tool_calls}) == 2

    after = await answer_tools(services, call, turn)
    assert "get_weather returned: get_weather: sunny" in after.text


@pytest.mark.parametrize("model", ["mock/plain", "mock/needs-responses"])
async def test_a_call_can_be_watched_while_it_is_written(
    services: Services, make_call: MakeCall, model: str
) -> None:
    seen: list[tuple[str, str]] = []

    async def watch(name: str, arguments: str) -> None:
        seen.append((name, arguments))

    call = make_call(model, "Call get_weather", tools=[WEATHER])
    turn = await services.model_client.complete(call, on_call=watch)
    [made] = turn.tool_calls
    assert {name for name, _ in seen} == {"get_weather"}
    assert json.loads(seen[-1][1]) == made.arguments


async def test_broken_arguments_are_a_message_to_the_model(
    services: Services, make_call: MakeCall
) -> None:
    call = make_call("mock/bad-json-args", tools=[WEATHER])
    turn = await services.model_client.complete(call)
    [made] = turn.tool_calls
    assert made.error is not None
    assert "not valid JSON" in made.error

    turn = await answer_tools(services, call, turn)  # the broken call can be sent back
    assert turn.tool_calls[0].error is None


async def test_a_call_cut_off_at_the_limit_says_so(services: Services, make_call: MakeCall) -> None:
    turn = await services.model_client.complete(make_call("odd/cut-tool-call", tools=[WEATHER]))
    assert turn.finish == Finish.TOOL_CALLS
    assert "cut off" in (turn.tool_calls[0].error or "")


async def test_a_tool_that_does_not_exist_is_named(services: Services, make_call: MakeCall) -> None:
    turn = await services.model_client.complete(make_call("odd/cut-tool-call", tools=[TIME]))
    assert 'no tool named "get_weather"' in (turn.tool_calls[0].error or "")
    assert "get_time" in (turn.tool_calls[0].error or "")


@pytest.mark.parametrize("model", ["mock/needs-reasoning", "mock/needs-responses"])
async def test_a_tool_turn_goes_back_to_its_author_with_its_reasoning(
    services: Services, make_call: MakeCall, model: str
) -> None:
    call = make_call(model, "Call get_weather", tools=[WEATHER])
    turn = await services.model_client.complete(call)
    after = await answer_tools(services, call, turn)
    assert after.text.startswith("Done.")


async def test_reasoning_never_goes_to_another_model(
    services: Services, make_call: MakeCall
) -> None:
    call = make_call("mock/needs-reasoning", "Call get_weather", tools=[WEATHER])
    turn = await services.model_client.complete(call)
    assert turn.raw["reasoning_details"][0]["type"] == "reasoning.encrypted"
    for other in ("mock/plain", "mock/reasoning"):
        call.model_ref = make_call(other).model_ref
        assert (await answer_tools(services, call, turn)).text.startswith("Done.")


async def test_a_model_that_needs_the_responses_api_is_asked_there_from_then_on(
    services: Services, make_call: MakeCall, ledger: Ledger, job: JobRow
) -> None:
    call = make_call("mock/needs-responses", "Call get_weather", tools=[WEATHER])
    turn = await services.model_client.complete(call)
    assert turn.tool_calls[0].name == "get_weather"
    assert "Responses API" in turn.notes[0]
    entries = await ledger()
    assert [entry.actual_usd == 0 for entry in entries] == [True, False]
    assert [entry.purpose for entry in entries] == [SpendPurpose.WORK, SpendPurpose.RETRY]
    assert (await services.models.get(call.model_ref)).wire == "responses"
    events = [event.type for event in await services.events.read(job_id=job.id)]
    assert "model.degraded" in events

    await services.model_client.complete(call)
    assert len(await ledger()) == 3  # this time without trying the other way first


async def test_without_a_responses_api_the_model_stops_reasoning_instead(
    services: Services, make_call: MakeCall, ledger: Ledger
) -> None:
    call = make_call("odd/no-responses-api", "Call get_weather", tools=[WEATHER])
    turn = await services.model_client.complete(call)
    assert turn.tool_calls[0].name == "get_weather"
    before = len(await ledger())
    await services.model_client.complete(call)
    assert len(await ledger()) == before + 1


async def test_tools_are_described_in_text_when_there_is_no_tool_calling(
    services: Services, make_call: MakeCall
) -> None:
    seen: list[str] = []

    async def show(text: str) -> None:
        seen.append(text)

    call = make_call("odd/text-tools", "What is the weather?", tools=[WEATHER], system="Be kind.")
    turn = await services.model_client.complete(call, show)
    [made] = turn.tool_calls
    assert (made.name, made.arguments, made.error) == ("get_weather", {"city": "Lisbon"}, None)
    assert (turn.text, turn.finish) == ("I will look.", Finish.TOOL_CALLS)
    assert seen[-1] == "I will look."
    assert not any("<" in text for text in seen)  # the notation is never shown
    assert "less reliable" in turn.notes[0]
    assert (await services.models.get(call.model_ref)).tools.value is False

    after = await answer_tools(services, call, turn)
    assert '<tool_result name="get_weather">\nget_weather: sunny' in after.text


async def test_a_broken_call_in_text_is_reported_too(
    services: Services, make_call: MakeCall
) -> None:
    call = make_call("odd/text-tools", "A broken one", tools=[WEATHER])
    turn = await services.model_client.complete(call)
    [made] = turn.tool_calls
    assert made.name == "get_weather"
    assert "not valid JSON" in (made.error or "")
    await answer_tools(services, call, turn)


@pytest.mark.parametrize(
    ("model", "changes"),
    [
        ("odd/completion-field", {}),
        ("odd/own-temperature", {"temperature": 0.2}),
        ("odd/no-effort", {"reasoning_effort": "high"}),
        ("odd/small-answers", {}),
    ],
)
async def test_parameters_a_model_refuses_are_left_out_from_then_on(
    services: Services, make_call: MakeCall, ledger: Ledger, model: str, changes: dict[str, Any]
) -> None:
    for expected in (2, 3):
        turn = await services.model_client.complete(make_call(model, **changes))
        assert turn.text == "Mock reply to: Hello"
        assert len(await ledger()) == expected


async def test_what_was_learned_is_tried_again_after_a_week(
    services: Services, make_call: MakeCall, ledger: Ledger, clock: FakeClock
) -> None:
    call = make_call("odd/own-temperature", temperature=0.2)
    await services.model_client.complete(call)
    clock.advance(8 * 24 * 3600)
    await services.model_client.complete(call)
    assert len(await ledger()) == 4


async def test_a_rate_limit_is_waited_out(
    services: Services, make_call: MakeCall, ledger: Ledger, clock: FakeClock
) -> None:
    started = clock.monotonic()
    turn = await services.model_client.complete(make_call("mock/rate-limited"))
    assert turn.text == "Mock reply to: Hello"
    assert clock.monotonic() - started >= 1  # what Retry-After asked for
    refused, answered = await ledger()
    assert (refused.actual_usd, refused.purpose) == (0, SpendPurpose.WORK)
    assert answered.purpose == SpendPurpose.RETRY


async def test_a_long_wait_is_left_to_the_caller(
    services: Services, make_call: MakeCall, ledger: Ledger
) -> None:
    with pytest.raises(ModelUnavailable) as error:
        await services.model_client.complete(make_call("odd/patience"))
    assert error.value.retry_after == 600
    assert len(await ledger()) == 1


@pytest.mark.parametrize("model", ["mock/overloaded", "mock/error-200"])
async def test_a_gateway_that_stays_down_costs_nothing(
    services: Services, make_call: MakeCall, ledger: Ledger, model: str
) -> None:
    with pytest.raises(ModelUnavailable):
        await services.model_client.complete(make_call(model))
    entries = await ledger()
    assert len(entries) == 4
    assert all(entry.actual_usd == 0 and entry.settled for entry in entries)


@pytest.mark.parametrize("model", ["mock/midstream-error", "mock/truncated"])
async def test_an_answer_that_breaks_off_is_never_taken_for_a_whole_one(
    services: Services, make_call: MakeCall, ledger: Ledger, model: str
) -> None:
    with pytest.raises(ModelInterrupted) as error:
        await services.model_client.complete(make_call(model))
    assert error.value.partial.startswith("Here is the beginning")
    [entry] = await ledger()  # not repeated: a part of it was already shown
    assert (entry.basis, entry.actual_usd) == (CostBasis.UNKNOWN, entry.reserved_usd)


async def test_usage_that_is_not_reported_counts_at_its_most(
    services: Services, make_call: MakeCall, ledger: Ledger, job: JobRow
) -> None:
    turn = await services.model_client.complete(make_call("mock/no-usage"))
    assert turn.usage.reported is False
    [entry] = await ledger()
    assert (entry.basis, entry.actual_usd) == (CostBasis.UNKNOWN, entry.reserved_usd)
    assert (await services.budget.summary(job.id)).unknown_calls == 1


@pytest.mark.parametrize(
    ("model", "expected", "words"),
    [
        ("mock/unauthorized-client", ClientNotAllowed, "Your key may be fine"),
        ("mock/context-exceeded", ContextOverflow, "too long"),
        ("odd/no-credit", PaymentRequired, "no credit"),
        ("odd/blocked", ContentRefused, "content policy"),
    ],
)
async def test_refusals_that_waiting_does_not_help_are_told_apart(
    services: Services,
    make_call: MakeCall,
    ledger: Ledger,
    model: str,
    expected: type[Exception],
    words: str,
) -> None:
    with pytest.raises(expected, match=words):
        await services.model_client.complete(make_call(model))
    assert {entry.actual_usd for entry in await ledger()} == {0}


async def test_a_refused_client_shows_at_the_gateway_until_a_call_works(
    services: Services, make_call: MakeCall, gateway_id: str
) -> None:
    with pytest.raises(ClientNotAllowed):
        await services.model_client.complete(make_call("mock/unauthorized-client"))
    gateway = await services.gateways.get(gateway_id)
    assert gateway.status == "error"
    assert "approved" in gateway.status_detail
    await services.model_client.complete(make_call("mock/plain"))
    assert (await services.gateways.get(gateway_id)).status == "ok"


async def test_a_conversation_beyond_the_window_is_not_sent(
    services: Services, make_call: MakeCall, ledger: Ledger
) -> None:
    with pytest.raises(ContextOverflow):
        await services.model_client.complete(make_call("mock/small-context", "word " * 20_000))
    assert await ledger() == []
    # Near the limit, the answer gets the room that is left.
    turn = await services.model_client.complete(make_call("mock/small-context", "word " * 4_500))
    assert turn.finish == Finish.STOP


async def test_cancelling_closes_the_stream_and_settles(
    services: Services, make_call: MakeCall, ledger: Ledger, job: JobRow
) -> None:
    begun = asyncio.Event()

    async def show(text: str) -> None:
        begun.set()

    asking = asyncio.create_task(services.model_client.complete(make_call("mock/slow"), show))
    await begun.wait()
    asking.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asking
    [entry] = await ledger()
    assert entry.settled
    assert (entry.basis, entry.actual_usd) == (CostBasis.UNKNOWN, entry.reserved_usd)
    assert (await services.budget.summary(job.id)).reserved_usd == 0


async def test_cancelling_at_any_moment_leaves_nothing_reserved(
    services: Services, make_call: MakeCall, job: JobRow
) -> None:
    async def ask_and_stop(delay: float) -> None:
        asking = asyncio.create_task(services.model_client.complete(make_call("mock/slow")))
        await asyncio.sleep(delay)
        asking.cancel()
        await asyncio.wait([asking])

    await asyncio.gather(*(ask_and_stop(step * 0.004) for step in range(30)))
    assert (await services.budget.summary(job.id)).reserved_usd == 0


async def test_an_error_while_showing_text_still_settles(
    services: Services, make_call: MakeCall, ledger: Ledger
) -> None:
    async def fail(text: str) -> None:
        raise ValueError("the screen is gone")

    with pytest.raises(ValueError, match="screen"):
        await services.model_client.complete(make_call("mock/plain"), fail)
    assert (await ledger())[0].settled


async def test_the_last_money_buys_a_shorter_answer(
    services: Services, make_call: MakeCall, job: JobRow
) -> None:
    async with services.database.session() as session:
        row = await session.get_one(JobRow, job.id)
        row.limits = {"budget_usd": "0.02"}
    turn = await services.model_client.complete(make_call("mock/plain"))
    assert "Limited to" in turn.notes[0]
    with pytest.raises(BudgetExceeded):
        await services.model_client.complete(make_call("mock/plain", "word " * 50_000))


async def test_an_unknown_price_stops_the_call_until_a_person_enters_one(
    services: Services, make_call: MakeCall, ledger: Ledger
) -> None:
    for model in ("mock/unpriced", "mock/router"):
        with pytest.raises(PriceUnknown):
            await services.model_client.complete(make_call(model))
    call = make_call("mock/unpriced")
    owner = (await services.people.everyone())[0]
    edit = ModelEdit(input_usd_per_million=Decimal(2), output_usd_per_million=Decimal(8))
    await services.models.edit(call.model_ref, edit, owner)
    turn = await services.model_client.complete(call)
    [entry] = await ledger()
    assert entry.basis == CostBasis.COMPUTED
    expected = turn.usage.input_tokens * 2 + turn.usage.output_tokens * 8
    assert entry.actual_usd == Decimal(expected) / 1_000_000


async def test_a_router_reports_which_model_it_chose(
    services: Services, make_call: MakeCall, job: JobRow, ledger: Ledger
) -> None:
    async with services.database.session() as session:
        row = await session.get_one(JobRow, job.id)
        row.limits = {"budget_usd": "1", "allow_unknown_price": True}
    turn = await services.model_client.complete(make_call("mock/router"))
    assert turn.model == "mock/plain"
    assert turn.notes == ("mock/plain answered, although mock/router was asked.",)
    [entry] = await ledger()
    assert (entry.reserved_usd, entry.basis) == (0, CostBasis.REPORTED)


async def test_limits_on_models_hold_before_anything_is_sent(
    services: Services, make_call: MakeCall, job: JobRow, ledger: Ledger, gateway_id: str
) -> None:
    call = make_call("mock/plain")
    async with services.database.session() as session:
        row = await session.get_one(JobRow, job.id)
        row.limits = {"allowed_models": [f"{gateway_id}/mock/free"]}
    with pytest.raises(ModelNotAllowed, match="allowed models"):
        await services.model_client.complete(call)
    await services.model_client.complete(make_call("mock/free"))

    owner = (await services.people.everyone())[0]
    await services.models.edit(make_call("mock/free").model_ref, ModelEdit(enabled=False), owner)
    with pytest.raises(ModelNotAllowed, match="turned off"):
        await services.model_client.complete(make_call("mock/free"))
    assert len(await ledger()) == 1


async def test_images_are_not_silently_dropped(
    services: Services, make_call: MakeCall, ledger: Ledger
) -> None:
    messages = [{"role": "user", "content": [{"type": "text", "text": "See"}, IMAGE]}]
    turn = await services.model_client.complete(make_call("mock/plain", messages=messages))
    assert "See" in turn.text
    before = len(await ledger())
    with pytest.raises(ImagesUnsupported):
        await services.model_client.complete(make_call("mock/free", messages=messages))
    assert len(await ledger()) == before  # the gateway had said that this model cannot


async def test_thinking_that_a_server_leaves_in_the_text_is_not_the_answer(
    services: Services, make_call: MakeCall
) -> None:
    seen: list[str] = []

    async def show(text: str) -> None:
        seen.append(text)

    turn = await services.model_client.complete(make_call("odd/thinks-aloud"), show)
    assert (turn.text, turn.reasoning) == ("Hello to you.", "The user greets me.")
    assert not any("think" in text or "greets" in text for text in seen)


async def test_a_filtered_answer_is_not_a_finished_one(
    services: Services, make_call: MakeCall
) -> None:
    turn = await services.model_client.complete(make_call("odd/refusal"))
    assert (turn.text, turn.finish) == ("", Finish.CONTENT_FILTER)


async def test_side_by_side_calls_respect_the_budget_together(
    services: Services, make_call: MakeCall, job: JobRow
) -> None:
    async with services.database.session() as session:
        row = await session.get_one(JobRow, job.id)
        row.limits = {"budget_usd": "0.05"}
    results = await asyncio.gather(
        *(services.model_client.complete(make_call("mock/no-usage", f"{n}")) for n in range(12)),
        return_exceptions=True,
    )
    assert any(isinstance(result, BudgetExceeded) for result in results)
    summary = await services.budget.summary(job.id)
    assert summary.reserved_usd == 0
    assert 0 < summary.spent_usd <= Decimal("0.05")


async def test_no_model_of_the_mock_surprises_the_client(
    services: Services, make_call: MakeCall, gateway_id: str, job: JobRow
) -> None:
    """Whatever a gateway does, callers get a turn or one of the errors they know."""
    models = [
        m
        for m in await services.models.find("", gateway_id)
        if m.model_id.startswith(("mock/", "odd/")) and m.model_id != "mock/slow"
    ]
    assert len(models) > 30
    async with services.database.session() as session:
        row = await session.get_one(JobRow, job.id)
        row.limits = {"budget_usd": "500", "allow_unknown_price": True}

    for model in models:
        call = make_call(model.model_id, "Call get_weather", tools=[WEATHER])
        try:
            turn = await services.model_client.complete(call)
        except DobbyError:
            continue
        assert turn.text or turn.tool_calls or turn.finish != Finish.STOP
    assert (await services.budget.summary(job.id)).reserved_usd == 0
