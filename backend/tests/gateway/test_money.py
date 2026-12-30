"""What calls cost when gateways, budgets and people get in the way."""

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Any

import httpx2
import pytest

from dobby.budget.errors import PriceUnknown
from dobby.contract import CostBasis, ModelEdit
from dobby.gateway.errors import (
    ContextOverflow,
    PaymentRequired,
)
from dobby.services import Services
from dobby.store.tables import JobRow
from tests.support.clock import FakeClock

from .scripted import (
    FINE,
    ScriptedGateway,
    ask,
    delta,
    ledger,
    refusal,
    scripted_gateway,
    stream,
    usage,
)


@pytest.mark.parametrize(
    "reported",
    [usage(-5, -7), usage(10**12, 1), usage(1, 1, cost=1e30), usage(1, 1, cost=-2)],
)
async def test_unbelievable_usage_is_not_believed(
    services: Services, gateway: ScriptedGateway, reported: dict[str, Any]
) -> None:
    await ask(gateway, stream(delta(content="Fine."), delta("stop"), reported))
    [entry] = await ledger(services, gateway)
    assert entry.settled
    assert entry.actual_usd is not None
    assert 0 < entry.actual_usd <= entry.reserved_usd


async def test_an_error_after_the_work_was_done_is_paid_for(
    services: Services, gateway: ScriptedGateway
) -> None:
    failing = stream(usage(10, 500, cost="0.02"), {"error": {"message": "down", "code": 502}})
    await ask(gateway, failing, stream(*FINE))
    assert [entry.basis for entry in await ledger(services, gateway)] == [
        CostBasis.REPORTED,
        CostBasis.COMPUTED,
    ]


@pytest.mark.parametrize(("header", "basis"), [("0.0", "unknown"), ("0.003", "reported")])
async def test_a_cost_of_zero_in_a_header_means_that_nobody_knows(
    services: Services, job: JobRow, header: str, basis: str
) -> None:
    async with services.database.session() as session:
        row = await session.get_one(JobRow, job.id)
        row.limits = {"allow_unknown_price": True}
    gateway = await scripted_gateway(services, job.id, preset="litellm", key="k", priced=False)
    await ask(gateway, stream(*FINE, **{"x-litellm-response-cost": header}))
    [entry] = await ledger(services, gateway)
    assert entry.basis == basis
    assert entry.actual_usd == (None if basis == "unknown" else Decimal("0.003"))


async def test_other_calls_are_waited_for_when_they_hold_the_money(
    services: Services, gateway: ScriptedGateway, job: JobRow, clock: FakeClock
) -> None:
    async with services.database.session() as session:
        row = await session.get_one(JobRow, job.id)
        row.limits = {"budget_usd": "0.03"}  # enough for one full answer, and far from two
    first_done = asyncio.Event()

    async def finish_first(_: str) -> None:
        await first_done.wait()

    gateway.answers = [stream(*FINE)]
    first = asyncio.create_task(gateway.client.complete(gateway.call(), finish_first))
    while not gateway.requests:
        await asyncio.sleep(0.01)
    second = asyncio.create_task(gateway.client.complete(gateway.call()))
    started = clock.monotonic()
    async with asyncio.timeout(20):
        while clock.monotonic() < started + 6:
            await asyncio.sleep(0.01)
    assert len(gateway.requests) == 1
    first_done.set()
    await first
    assert (await second).notes == ()
    assert [body["max_tokens"] for body in gateway.requests] == [8_192, 8_192]


@pytest.mark.parametrize(
    ("message", "allowed"),
    [
        ("max_tokens is too large. This model supports at most 4,096 completion tokens", 4_096),
        ("Invalid max_tokens value, the valid range of max_tokens is [1, 4096]", 4_096),
        ("max_tokens: 8192 > 4096, which is the maximum allowed number of output tokens", 4_096),
    ],
)
async def test_a_limit_on_the_answer_is_read_however_it_is_written(
    services: Services, gateway: ScriptedGateway, message: str, allowed: int
) -> None:
    await ask(gateway, refusal(400, message), stream(*FINE))
    assert [body["max_tokens"] for body in gateway.requests] == [8_192, allowed]
    assert (await services.models.get(gateway.model_ref)).max_output_tokens == allowed


async def test_an_answer_that_does_not_fit_beside_the_question_is_made_shorter(
    services: Services, gateway: ScriptedGateway
) -> None:
    message = (
        "This model's maximum context length is 8192 tokens. However, you requested 8212 tokens "
        "(20 in the messages, 8192 in the completion). Please reduce the length."
    )
    await ask(gateway, refusal(400, message), stream(*FINE))
    assert 7_000 < gateway.requests[-1]["max_tokens"] < 8_192
    assert (await services.models.get(gateway.model_ref)).context_tokens == 8_192

    with pytest.raises(ContextOverflow):
        await ask(gateway, refusal(400, message), text="word " * 7_500)


async def test_a_long_conversation_leaves_the_answer_the_room_it_was_promised(
    services: Services, gateway: ScriptedGateway
) -> None:
    owner = (await services.people.everyone())[0]
    await services.models.edit(gateway.model_ref, ModelEdit(context_tokens=32_000), owner)
    await ask(gateway, stream(*FINE), text="reasonable words " * 5_000, max_output=6_000)
    assert gateway.requests[-1]["max_tokens"] == 6_000


async def test_the_last_credit_at_the_gateway_buys_a_shorter_answer(
    services: Services, gateway: ScriptedGateway
) -> None:
    message = "This request requires more credits, or fewer max_tokens. You can only afford {}."
    turn = await ask(gateway, refusal(402, message.format(2_000)), stream(*FINE))
    assert gateway.requests[-1]["max_tokens"] == 2_000
    assert "credit" in turn.notes[0]
    assert (await services.models.get(gateway.model_ref)).max_output_tokens is None
    with pytest.raises(PaymentRequired):
        await ask(gateway, refusal(402, message.format(20)))


async def test_nothing_stays_reserved_when_calls_are_stopped_at_any_moment(
    services: Services, gateway: ScriptedGateway
) -> None:
    async def slow_pieces() -> AsyncIterator[bytes]:
        for chunk in FINE:
            yield f"data: {json.dumps(chunk)}\n\n".encode()
            await asyncio.sleep(0.01)

    def respond(_: dict[str, Any]) -> httpx2.Response:
        headers = {"content-type": "text/event-stream"}
        return httpx2.Response(200, headers=headers, content=slow_pieces())

    async def stopped_after(seconds: float) -> None:
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(seconds):
                await gateway.client.complete(gateway.call())

    gateway.answers = [respond]
    await asyncio.gather(*(stopped_after(0.004 * number) for number in range(1, 41)))
    summary = await services.budget.summary(gateway.job_id)
    entries = await ledger(services, gateway)
    assert summary.reserved_usd == 0
    assert all(entry.settled for entry in entries)
    assert summary.spent_usd == sum(entry.actual_usd or 0 for entry in entries)


async def test_a_call_stopped_while_its_money_is_refused_still_stops(
    services: Services, gateway: ScriptedGateway, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = asyncio.Event()

    async def refuse_slowly(*_: Any, **__: Any) -> None:
        asked.set()
        await asyncio.sleep(0.05)
        raise PriceUnknown("No price.")

    monkeypatch.setattr(services.budget, "reserve", refuse_slowly)
    task = asyncio.create_task(gateway.client.complete(gateway.call()))
    await asked.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
