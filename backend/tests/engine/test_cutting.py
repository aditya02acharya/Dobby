"""When the view of an agent is cut, and what is still in it afterwards."""

from dataclasses import replace
from typing import Any

import pytest

from dobby.contract import SpendPurpose
from dobby.engine import findings, records
from dobby.engine.cutting import ViewState, reason_to_cut
from dobby.engine.equipment import equip
from dobby.engine.turn import ask
from dobby.gateway.types import Finish, ModelCall, ModelTurn
from dobby.store.tables import (
    CutRow,
    JobRow,
    MessageKind,
    MessageRow,
    NoteKind,
    NoteRow,
    StrandRow,
    ToolCallRow,
)
from dobby.tools.looking_back import Recall, RecallArguments
from dobby.tools.references import References
from dobby.tools.viewing import KeepInView, KeepInViewArguments

from .harness import Engine
from .long_walk import Walk

QUIET = ViewState(
    was_cut=True,
    new_round=False,
    same_equipment=True,
    same_model=True,
    tokens=50_000,
    older=40_000,
    let_go=0,
    room=180_000,
    working=100_000,
)


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({}, ""),
        ({"was_cut": False}, "start"),
        ({"new_round": True, "tokens": 90_000}, "round"),
        ({"tokens": 81_000}, "size"),
        ({"tokens": 81_000, "older": 4_000}, ""),  # one long step: nothing would be gained
        ({"tokens": 181_000, "older": 4_000}, "size"),  # but it has to fit
        ({"same_model": False}, ""),  # another model with enough room reads on
        ({"same_model": False, "tokens": 81_000}, "model"),
        ({"same_equipment": False}, "equipment"),
        ({"let_go": 25_000}, ""),
        ({"let_go": 25_001}, "let_go"),
        ({"working": 60_000, "room": 50_000, "tokens": 44_000}, ""),  # a small one is filled more
        ({"working": 60_000, "room": 50_000, "tokens": 45_001}, "size"),
    ],
)
def test_when_a_view_is_cut(changes: dict[str, Any], reason: str) -> None:
    assert reason_to_cut(replace(QUIET, **changes)) == reason


async def _cuts(walk: Walk) -> list[CutRow]:
    rows = await walk.engine.rows(CutRow, walk.job_id)
    return sorted(rows, key=lambda each: each.number)


async def _short_result(walk: Walk) -> tuple[str, str]:
    """A result that is small enough to be kept, by its number, and some words of it."""
    for message in reversed(walk.call.messages):
        if message["role"] == "tool" and len(message["content"]) < 1_200:
            words = message["content"].splitlines()[1]
            [row] = [
                each
                for each in await walk.engine.rows(MessageRow, walk.job_id)
                if each.raw.get("tool_call_id") == message["tool_call_id"]
            ]
            return await _number_of(walk, row), words
    return "", ""


async def _number_of(walk: Walk, result: MessageRow) -> str:
    calls = await walk.engine.rows(ToolCallRow, walk.job_id)
    [number] = [c.number for c in calls if c.call_id == result.raw["tool_call_id"]]
    return f"r{number}"


def _told(walk: Walk) -> str:
    return "\n\n".join(str(each["content"]) for each in walk.call.messages)


async def test_the_lead_decides_what_stays_in_view(engine: Engine) -> None:
    walk = Walk(engine, "mock/32k", rounds=1, steps=200)
    services = engine.services
    references = References(services.database, services.sources, services.deliverables)
    keep = KeepInView(services.database, references)
    recall = Recall(services.database, references)
    ref = words = ""
    kept_at = let_go_at = 0
    async for _ in walk.asked():
        ctx, cuts = walk.agent.turn.ctx, await _cuts(walk)
        if not ref:
            ref, words = await _short_result(walk)
            if ref:
                why = "every section draws on it"
                await keep(ctx, KeepInViewArguments(keep=[ref], why=why))
                kept_at = len(cuts)
        elif not let_go_at:
            assert words in _told(walk), "through every cut, word for word"
            if len(cuts) == kept_at + 2:
                [part] = [p for p in cuts[-1].parts if p["group"] == "kept"]
                assert (part["ref"], part["why"]) == (ref, "every section draws on it")
                await keep(ctx, KeepInViewArguments(let_go=[ref]))
                let_go_at = len(cuts)
        elif len(cuts) > let_go_at:
            break
    assert let_go_at, "it was kept through two cuts"
    assert words not in _told(walk)
    assert f"{ref} " in _told(walk) or f"{ref}:" in _told(walk), "the trail has its number"
    assert not [p for p in cuts[-1].parts if p["group"] == "kept"]
    found = await recall(ctx, RecallArguments(words=words[:80]))
    assert ref in found.text
    again = await keep(ctx, KeepInViewArguments(keep=[ref], why="needed after all"))
    assert words in again.text


async def test_a_model_that_keeps_all_it_can_still_has_room(engine: Engine) -> None:
    walk = Walk(engine, "mock/32k", rounds=2, steps=12)
    services = engine.services
    references = References(services.database, services.sources, services.deliverables)
    keep = KeepInView(services.database, references)
    async for asked in walk.asked():
        assert asked.tokens <= walk.agent.window.room
        ref, _ = await _short_result(walk)
        async with services.database.session() as session:
            rows = list((await session.get_one(StrandRow, walk.strand.id)).kept)
        before = [each["ref"] for each in rows]
        if ref and ref not in before:
            oldest = before[:1] if len(before) > 2 else []
            await keep(
                walk.agent.turn.ctx, KeepInViewArguments(keep=[ref], let_go=oldest, why="all")
            )
    assert "let_go" not in [each.reason for each in await _cuts(walk)], "that was too little"


async def test_new_limits_change_the_tools_with_one_cut(engine: Engine) -> None:
    walk = Walk(engine, "mock/200k", rounds=1, steps=12, result=3_000)
    async for asked in walk.asked():
        if asked.step == 6:
            async with engine.services.database.session() as session:
                job = await session.get_one(JobRow, walk.job_id)
                job.limits = job.limits | {"source_mode": "supplied_only"}
    assert "search_web" not in walk.agent.turn.box.by_name
    assert [each.reason for each in await _cuts(walk)] == ["start", "equipment"]


async def test_a_crash_during_a_cut_leaves_the_view_as_it_was(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    walk = Walk(engine, "mock/200k", rounds=1, steps=4, result=3_000)
    async for _ in walk.asked():
        pass
    before = walk.call.messages

    async def crash(*_: Any) -> None:
        raise ConnectionError("the process dies")

    async with walk.hold.write() as (_, job):
        job.limits = job.limits | {"source_mode": "supplied_only"}
    changed = await equip(walk.hold, job, walk.strand, "lead")
    monkeypatch.setattr("dobby.engine.cutting.mark_given", crash)  # the last thing it does
    with pytest.raises(ConnectionError):
        await ask(walk.hold, changed, SpendPurpose.WORK)
    openings = [
        each
        for each in await engine.rows(MessageRow, walk.job_id)
        if each.kind == MessageKind.OPENING
    ]
    assert (len(await _cuts(walk)), len(openings)) == (1, 1)
    monkeypatch.undo()
    await ask(walk.hold, changed, SpendPurpose.WORK)
    assert [each.reason for each in await _cuts(walk)] == ["start", "equipment"]
    assert before[0] != walk.call.messages[0]


async def test_findings_of_steps_that_leave_are_kept_with_where_they_stand(engine: Engine) -> None:
    walk = Walk(engine, "mock/200k", rounds=2, steps=8, result=9_000)
    async for asked in walk.asked():
        if asked.step == 9:
            break
    notes = {each.kind: each for each in await engine.rows(NoteRow, walk.job_id) if each.refs}
    assert notes[NoteKind.FOUND].refs == ["r3"]
    opening = str(walk.call.messages[0]["content"])
    assert "Found: The grid is the limit [r3]." in opening
    assert "Next: Compare the depots." in opening


async def test_an_answer_that_was_cut_off_loses_its_last_line_and_thinking_has_room(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    walk = Walk(engine, "mock/200k", rounds=2, steps=8, result=9_000)
    room = list[int | None]()
    whole = walk.complete

    async def cut_off(call: ModelCall, *more: Any) -> ModelTurn:
        turn = await whole(call, *more)
        if call.purpose == SpendPurpose.WORK:
            return turn
        room.append(call.max_output)
        return replace(turn, text=f"{turn.text}\nNEXT: Pay 4", finish=Finish.LENGTH)

    monkeypatch.setattr(walk, "complete", cut_off)
    monkeypatch.setattr(findings, "may", lambda _: True)  # nobody said that it does not think
    async for asked in walk.asked():
        if asked.step == 9:
            break
    notes = [each.text for each in await engine.rows(NoteRow, walk.job_id)]
    assert "Compare the depots." in notes
    assert "Pay 4" not in notes
    assert room
    assert all(each and each > 8_000 for each in room)


async def test_steps_too_old_to_be_loaded_are_counted(
    engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(records, "_CALLS", 3)
    walk = Walk(engine, "mock/200k", rounds=2, steps=8, result=9_000)
    async for asked in walk.asked():
        if asked.step == 6:
            break
    async with engine.services.database.session() as session:
        job = await session.get_one(JobRow, walk.job_id)
        loaded = await records.load_strand(session, job, walk.agent.strand)
    numbers = [each.number for each in await engine.rows(ToolCallRow, walk.job_id)]
    assert len(loaded.calls) == 3
    assert loaded.earlier_calls == len(numbers) - 3
