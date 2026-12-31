"""Far more history than any window holds: 100 rounds, 105 instructions, 5 million tokens."""

import re
from statistics import median

import pytest
from sqlalchemy import select

from dobby.contract import StrandRole
from dobby.engine.view import ContextTooSmall
from dobby.store.tables import StrandRow, ToolCallRow
from dobby.tools.looking_back import Recall, RecallArguments
from dobby.tools.references import References

from .harness import Engine
from .long_walk import Asked, Walk


def _told(asked: Asked) -> str:
    return "\n\n".join(str(each["content"]) for each in asked.call.messages if each["content"])


def _is_acceptable(asked: Asked) -> None:
    """What gateways insist on: every call is answered, no answer comes without its call, and no
    two messages of a person stand in a row."""
    open_calls: list[str] = []
    before = ""
    for message in asked.call.messages:
        if message["role"] == "tool":
            open_calls.remove(message["tool_call_id"])
        else:
            assert not open_calls
            assert not before == message["role"] == "user"
            open_calls += [call["id"] for call in message.get("tool_calls") or []]
        before = message["role"]
    assert not open_calls
    assert asked.call.messages[0]["role"] == asked.call.messages[-1]["role"] == "user"


async def _walked(walk: Walk) -> list[Asked]:
    """Each question is looked at when it is asked."""
    every: list[Asked] = []
    async for asked in walk.asked():
        if every and every[-1].cuts == asked.cuts:  # so gateways can cache everything before
            before = every[-1].call.messages
            assert asked.call.messages[: len(before)] == before, f"step {asked.step}"
        _is_acceptable(asked)
        assert asked.tokens <= walk.agent.window.room, f"step {asked.step}"
        told = _told(asked)
        opening = str(asked.call.messages[0]["content"])
        for number, text in enumerate(walk.instructions, start=1):
            assert text in told, f"instruction {number} at step {asked.step}"
            assert opening.count(text) <= 2, "in what binds it, and as the news it was"
        # A round begins after the work was handed in, and so without the steps before it.
        for result in [] if asked.step % walk.steps == 1 else asked.last_results:
            beginning = result[:200]
            assert beginning in told, f"the last results at step {asked.step}"
        every.append(asked)
    return every


async def _found_again(walk: Walk) -> None:
    services = walk.engine.services
    recall = Recall(
        services.database, References(services.database, services.sources, services.deliverables)
    )
    assert len(walk.facts) == 60
    for fact in walk.facts:
        words = re.sub(r"\s*\S*" + re.escape(fact.code) + r"\S*", "", fact.text)
        found = ""
        for start in (0, 10):
            asked = RecallArguments(words=words, start=start)
            found += (await recall(walk.agent.turn.ctx, asked)).text
        assert fact.code in found, fact


async def test_a_hundred_rounds_in_a_small_window(engine: Engine) -> None:
    walk = Walk(engine, "mock/32k")
    every = await _walked(walk)
    assert walk.history > 5_000_000
    assert len(walk.instructions) == 105
    assert median(each.tokens for each in every) < 21_000
    early = median(e.tokens - e.said for e in every if 10 <= e.round < 20)
    late = median(e.tokens - e.said for e in every if e.round > 90)
    assert late <= early * 1.2
    await _found_again(walk)


async def test_the_same_job_in_a_large_window(engine: Engine) -> None:
    walk = Walk(engine, "mock/200k")
    every = await _walked(walk)
    assert max(each.tokens for each in every) <= 200_000
    await _found_again(walk)


async def test_two_hundred_instructions_are_too_many_and_none_is_dropped(engine: Engine) -> None:
    walk = Walk(engine, "mock/32k", rounds=200, steps=1)
    with pytest.raises(ContextTooSmall) as stopped:
        async for asked in walk.asked():
            told = _told(asked)
            assert all(text in told for text in walk.instructions)
    assert stopped.value.said > 0.4


async def test_a_full_view_has_room_for_who_is_at_work(engine: Engine) -> None:
    """The line at the end of every question names them. Where people have said almost too much,
    the view was cut without counting it, and the job stopped for a reason that was not true."""
    walk = Walk(engine, "mock/32k", rounds=100, steps=2, words=100, result=9_000)
    with pytest.raises(ContextTooSmall) as stopped:
        async for asked in walk.asked():
            assert asked.tokens <= walk.agent.window.room
            if asked.step == 1:
                await _engage(walk, 8)
            await _keep_the_last(walk, 10)
    assert stopped.value.said > 0.4


async def _keep_the_last(walk: Walk, results: int) -> None:
    async with walk.hold.write() as (session, _):
        strand = await session.get_one(StrandRow, walk.strand.id)
        numbers = select(ToolCallRow.number).order_by(ToolCallRow.number.desc()).limit(results)
        kept = {"tokens": 0, "why": "", "at_step": 0, "cuts": 0}
        strand.kept = [{"ref": f"r{n}", **kept} for n in await session.scalars(numbers)]


async def _engage(walk: Walk, assistants: int) -> None:
    async with walk.hold.write() as (session, job):
        for number in range(assistants):
            title = f"{number}. {walk.prose(180)}"
            session.add(
                StrandRow(
                    job_id=job.id, role=StrandRole.ASSISTANT, title=title, assignment="Count.",
                    model=job.model, created_at=walk.engine.clock.now(),
                )
            )  # fmt: skip
