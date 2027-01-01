"""Rounds when things are taken back, meet each other, or are cut off half way."""

import asyncio
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import event

from dobby.checks.records import load
from dobby.contract import (
    ActionStatus,
    Ask,
    ClauseEdit,
    ClauseOrigin,
    CommandEdit,
    CommandKind,
    JobStatus,
    Limits,
    RoundStatus,
    Standing,
    VersionCreate,
)
from dobby.core.errors import Conflict
from dobby.store.tables import ActionRow, AskAnswerRow, ClauseRow, JobRow, QuestionRow, RoundRow
from tests.support.points import point

from .test_rounds import FRENCH, LETTER, detail, finished, revise, say, stop
from .world import World


def _lists_depots(world: World, command_id: str) -> ClauseRow:
    values: dict[str, Any] = {"job_id": world.job_id, "command_id": command_id, "round": 2}
    return ClauseRow(number=2, text="Lists the depots", origin=ClauseOrigin.READ, **values)


# --- Going back ------------------------------------------------------------------------------


async def test_an_answer_after_going_back_is_new_to_the_agent(world, reviewer, clock) -> None:
    await finished(world, clock)
    guess = point(world.job_id, clock.now(), assumption="By post", number=1)
    await world.add(guess)
    await world.gate.reconsider(world.job_id)
    clock.advance(60)
    await revise(world, clock, "In French.")
    briefs = world.services.briefs
    await briefs.answer(world.job_id, guess.id, "By mail", world.owner)
    await world.change(QuestionRow, guess.id, seen_at_step=2)
    await world.decide()
    clock.advance(60)
    await say(world, CommandKind.REVISE, from_round=1)
    await briefs.answer(world.job_id, guess.id, "By courier", world.owner)
    outcome = await world.gate.preview(world.job_id)
    assert any("By courier" in each.text for each in outcome.gaps), "nobody has read it yet"


async def test_going_back_puts_an_instruction_in_force_again(world, reviewer, clock) -> None:
    """Its line comes back, so its words have to."""
    await finished(world, clock)
    word = await revise(world, clock, "Also list the depots.")
    await world.add(_lists_depots(world, word.id))
    await world.decide()
    clock.advance(60)
    await revise(world, clock, "Shorter.")
    edit = CommandEdit(withdrawn=True)
    await world.services.commands.change(world.job_id, word.id, edit, world.owner)
    assert [each.active for each in (await detail(world)).brief.clauses] == [True, False]
    await world.decide()
    clock.advance(60)
    asked = len(reviewer.requests)
    await say(world, CommandKind.REVISE, from_round=2)
    now = await detail(world)
    assert [each.active for each in now.brief.clauses] == [True, True]
    assert {each.text: each.standing for each in now.commands if each.text} == {
        "Also list the depots.": Standing.IN_FORCE,
        "Shorter.": Standing.WITHDRAWN,
    }
    await world.change(JobRow, world.job_id, status=JobStatus.RUNNING)
    assert (await world.decide()).status == JobStatus.COMPLETE
    assert len(reviewer.requests) == asked


async def test_going_back_brings_the_other_forms_back_into_step(world, reviewer, clock) -> None:
    letter = await finished(world, clock)
    words = await world.deliver(LETTER, filename="letter.md")
    await world.services.deliverables.same(world.job_id, words, letter)
    await world.decide()
    await revise(world, clock, "In French.")
    await world.deliver(FRENCH, filename="letter.txt")
    behind = [bool(each.stale_reason) for each in (await detail(world)).deliverables]
    assert behind == [False, True]
    await world.decide()
    clock.advance(60)
    await say(world, CommandKind.REVISE, from_round=1)
    assert not any(each.stale_reason for each in (await detail(world)).deliverables)


@pytest.mark.parametrize("stops", [True, False])
async def test_what_stands_again_is_nobodys_edit(world, reviewer, clock, stops: bool) -> None:
    """It carries the name of whoever went back. Merged as their wording, it swallowed what the
    agent wrote next for the very words with which they went back."""
    letter = await finished(world, clock)
    await revise(world, clock, "In French.")
    await world.deliver(FRENCH, filename="letter.txt")
    if stops:
        await stop(world, keep="earlier")
        clock.advance(60)
        await revise(world, clock, "Say goodbye.")
    else:
        await world.decide()
        clock.advance(60)
        await revise(world, clock, "Say goodbye.", from_round=1)
    files, longer = world.services.deliverables, f"{LETTER}\nGoodbye.\n"
    await files.write(world.job_id, letter, longer.encode(), base_version=2)
    assert await files.text(world.job_id, letter) == longer

    # An edit that somebody makes from here on is one.
    [now] = await files.of_job(world.job_id)
    theirs = longer.replace("lower", "much lower")
    edit = VersionCreate(text=theirs, base_version=now.current_version)
    await files.edit(world.job_id, letter, edit, world.owner)
    more = longer.replace("Goodbye.", "Goodbye, and thank you.")
    await files.write(world.job_id, letter, more.encode(), base_version=now.current_version)
    assert "much lower" in await files.text(world.job_id, letter)
    assert "thank you" in await files.text(world.job_id, letter)


# --- Stopping in the moment in which the round ends --------------------------------------------


async def test_the_earlier_result_is_kept_also_when_the_round_just_ended(world, reviewer, clock):
    await finished(world, clock)
    await revise(world, clock, "In French.")
    await world.deliver(FRENCH, filename="letter.txt")
    await world.checks.run(world.job_id)
    await say(world, CommandKind.CANCEL, keep="earlier")
    await world.gate.decide(world.job_id)  # the worker had looked into its inbox before
    after = await detail(world)
    assert [each.status for each in after.rounds] == [RoundStatus.DONE, RoundStatus.SET_ASIDE]
    [letter] = after.deliverables
    assert await world.services.deliverables.text(world.job_id, letter.id) == LETTER


@pytest.mark.parametrize("is_refused", [True, False])
async def test_what_a_round_wanted_that_was_undone_is_not_asked(
    world, reviewer, clock, is_refused: bool
) -> None:
    """The result before it was complete, and is so after any later look at it."""
    await finished(world, clock)
    await revise(world, clock, "Send it to ann@example.com.")
    proposed = await world.action(
        status=ActionStatus.PROPOSED, decided_by=None, receipt="", proposed_at=clock.now()
    )
    if is_refused:
        refused = {"status": ActionStatus.DENIED, "decided_by": "Ann", "guidance": "No."}
        await world.change(ActionRow, proposed.id, **refused)
    clock.advance(5)
    await stop(world, keep="earlier")
    await world.services.actions.void_open(world.job_id, "The job has ended.")
    outcome = await world.gate.reconsider(world.job_id)
    assert (outcome.status, outcome.gaps) == (JobStatus.COMPLETE, [])


async def test_an_undone_round_settles_nothing_that_was_open(world, reviewer, clock) -> None:
    await world.job("Recommend a supplier.", ["Names one supplier"])
    await world.deliver(LETTER, filename="letter.txt")
    await world.action(status=ActionStatus.PROPOSED, decided_by=None, receipt="")
    await world.decide()
    clock.advance(1)
    await world.services.actions.void_open(world.job_id, "The job has ended.")
    before = await world.gate.reconsider(world.job_id)
    clock.advance(60)
    await revise(world, clock, "In French.")
    await stop(world, keep="earlier")
    after = await world.gate.reconsider(world.job_id)
    assert after.status == JobStatus.PARTIAL
    assert [each.text for each in after.gaps] == [each.text for each in before.gaps]


# --- Taking back -------------------------------------------------------------------------------


async def test_no_approval_outlives_the_instruction_it_may_rest_on(
    world, reviewer, clock, monkeypatch
) -> None:
    """Also when everything ends right after the instruction was taken back."""
    await finished(world, clock)
    word = await revise(world, clock, "Send it to ann@example.com.")
    approved = await world.action(
        status=ActionStatus.APPROVED, expires_at=clock.now() + timedelta(hours=1)
    )
    await world.change(ActionRow, approved.id, proposed_at=clock.now())

    async def killed(*_: Any, **__: Any) -> None:
        raise RuntimeError("killed")

    monkeypatch.setattr(world.services.checks, "plan", killed)
    with pytest.raises(RuntimeError):
        await world.services.commands.change(
            world.job_id, word.id, CommandEdit(withdrawn=True), world.owner
        )
    async with world.services.database.session() as session:
        row = await session.get_one(ActionRow, approved.id)
        assert row.status == ActionStatus.PROPOSED


async def test_lines_go_with_an_instruction_also_when_a_check_was_made_again(
    world, reviewer, clock
) -> None:
    await finished(world, clock)
    word = await revise(world, clock, "Also list the depots.")
    await world.add(_lists_depots(world, word.id))
    await world.decide()
    clock.advance(60)
    edit = CommandEdit(withdrawn=True)
    await world.services.commands.change(world.job_id, word.id, edit, world.owner)
    clock.advance(60)
    check = (await world.now())["requirement_met"]
    await world.checks.rerun(world.job_id, check.id, world.owner)
    await world.change(JobRow, world.job_id, status=JobStatus.RUNNING)
    await world.decide()
    clock.advance(60)
    await say(world, CommandKind.REVISE, "Shorter.")
    assert [each.active for each in (await detail(world)).brief.clauses] == [True, False]


async def test_a_line_is_not_met_by_what_was_judged_with_other_words(world, reviewer, clock):
    """The letter became French because of the words. Without them, the line asks for English."""
    await world.job("Recommend a supplier.", ["It is in English"])
    await world.deliver(LETTER, filename="letter.txt")
    await world.decide()
    clock.advance(60)
    word = await revise(world, clock, "Write it in French.")
    [line] = (await detail(world)).brief.clauses
    later = {"command_id": word.id, "words": "Write it in French", "suggestion": ""}
    await world.change(ClauseRow, line.id, changed_by=[later])
    await world.deliver(FRENCH, filename="letter.txt")
    assert (await world.decide()).status == JobStatus.COMPLETE
    edit = ClauseEdit(unchanged_by=word.id)
    await world.services.briefs.edit(world.job_id, line.id, edit, world.owner)
    after = await detail(world)
    assert after.brief.clauses[0].changed_by == []
    assert after.status == JobStatus.PARTIAL
    [gap] = after.outcome.gaps
    assert "no longer counts" in gap.finding


async def test_taking_back_and_thinking_better_of_it_costs_a_result_nothing(world, reviewer, clock):
    await finished(world, clock)
    word = await revise(world, clock, "Also list the depots.")
    await world.decide()
    clock.advance(60)
    for withdrawn in (True, False):
        edit = CommandEdit(withdrawn=withdrawn)
        await world.services.commands.change(world.job_id, word.id, edit, world.owner)
        clock.advance(60)
    assert (await world.gate.reconsider(world.job_id)).status == JobStatus.COMPLETE


# --- Two at once ----------------------------------------------------------------------------------


async def test_terms_are_never_dropped_when_the_round_ends_meanwhile(world, reviewer, clock):
    await finished(world, clock)
    await revise(world, clock, "In French.")
    rounds, vet = world.services.rounds, world.services.rounds.vet
    ended = []

    async def slow(*given: Any) -> Any:
        terms = await vet(*given)
        ended.append(await world.decide())
        return terms

    rounds.vet = slow
    wanted = {"limits": Limits(working_minutes=30)}
    with pytest.raises(Conflict, match="still under way"):
        await say(world, CommandKind.REVISE, "Shorter.", **wanted)
    assert not ended


async def test_two_revisions_at_once_open_one_round(world, reviewer, clock) -> None:
    await finished(world, clock)
    await asyncio.gather(
        *(say(world, CommandKind.REVISE, text) for text in ("Shorter.", "In French."))
    )
    now = await detail(world)
    assert (now.round, len(now.rounds)) == (2, 2)
    assert {each.round for each in now.commands} == {2}
    assert sorted(each.kind for each in now.commands) == ["revise", "steer"]


async def test_two_who_go_back_at_once_open_one_round(world, reviewer, clock) -> None:
    await finished(world, clock)
    await revise(world, clock, "In French.")
    await world.deliver(FRENCH, filename="letter.txt")
    await world.decide()
    clock.advance(60)
    results = await asyncio.gather(
        *(say(world, CommandKind.REVISE, from_round=1) for _ in range(3)), return_exceptions=True
    )
    assert sum(isinstance(each, Conflict) for each in results) == 2, results
    now = await detail(world)
    assert (now.round, now.deliverables[0].current_version) == (3, 3)


async def test_an_opening_that_is_cut_off_leaves_everything_as_it_was(
    world, reviewer, clock, monkeypatch
) -> None:
    await finished(world, clock)
    await revise(world, clock, "In French.")
    await world.deliver(FRENCH, filename="letter.txt")
    await world.decide()
    clock.advance(60)
    before = await detail(world)

    async def killed(*_: Any, **__: Any) -> None:
        raise RuntimeError("killed")

    monkeypatch.setattr(world.services.materials, "add", killed)
    with pytest.raises(RuntimeError):
        await say(world, CommandKind.REVISE, from_round=1)
    assert await detail(world) == before


# --- What stands over a result -------------------------------------------------------------------


async def test_an_accepted_gap_is_no_yes_to_the_headline(world, reviewer) -> None:
    await world.job("Recommend a supplier.", ["Names one supplier"])
    await world.deliver(LETTER, filename="letter.txt")
    said = {"report": "", "headline": "The second supplier is cheapest"}
    await world.tool_call("submit", {}, said, finished_at=world.services.clock.now())
    reviewer.problems = lambda _: [
        {"where": "the headline", "problem": "It is the first.", "fix": "Say so.", "must_fix": True}
    ]
    await world.decide()
    failed = (await world.now())["reader_review"]
    await world.checks.waive(world.job_id, failed.id, "Fine", world.owner)
    after = await detail(world)
    assert after.status == JobStatus.COMPLETE
    assert after.headline == "Complete, with 1 gap accepted by a person"


# --- Many rounds ---------------------------------------------------------------------------


async def test_a_job_with_many_rounds_is_read_without_their_states(world, reviewer, clock) -> None:
    await finished(world, clock)
    kept = [{"text": "x" * 1000}] * 500
    async with world.services.database.session() as session:
        for number in range(2, 42):
            session.add(
                RoundRow(
                    job_id=world.job_id, number=number, by="Ann", status=RoundStatus.DONE,
                    opened_at=clock.now(), closed_at=clock.now(), model="m",
                    clauses=kept, checks=kept,
                )
            )  # fmt: skip
        job = await session.get_one(JobRow, world.job_id)
        job.round = 41
    asked: list[str] = []
    engine = world.services.database.engine.sync_engine

    def note(_c: Any, _cur: Any, statement: str, *_: Any) -> None:
        asked.append(statement)

    event.listen(engine, "before_cursor_execute", note)
    try:
        assert len((await detail(world)).rounds) == 41
    finally:
        event.remove(engine, "before_cursor_execute", note)
    several = [each for each in asked if "FROM rounds" in each and "rounds.checks" in each]
    assert all("LIMIT" in each or "rounds.number =" in each for each in several)


async def test_what_was_decided_goes_with_the_round_that_is_taken_back(world, reviewer, clock):
    await finished(world, clock)
    word = await revise(world, clock, "Take the second one.")
    ask = Ask(id="ask_1", text="Which one?", covers=[], answers=[])
    await world.add(
        AskAnswerRow(
            job_id=world.job_id, round=1, ask_id="ask_1", asked=ask.model_dump(mode="json"),
            words="The second.", by="Ann", at=clock.now(), command_id=word.id,
        )
    )  # fmt: skip

    async def counts() -> int:
        settings = await world.services.preferences.get()
        async with world.services.database.session() as session:
            return len((await load(session, settings, world.job_id)).ask_answers)

    assert await counts() == 1
    await world.services.commands.change(
        world.job_id, word.id, CommandEdit(withdrawn=True), world.owner
    )
    assert await counts() == 0
