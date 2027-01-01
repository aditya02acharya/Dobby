"""What a person decides about a result. Through the services, with a reviewer that is scripted."""

import asyncio
from typing import Any
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import func, select

from dobby.choices.basis import read_record as read_choices
from dobby.contract import (
    Act,
    ActionStatus,
    AskAnswer,
    CheckStatus,
    CommandCreate,
    CommandKind,
    CommandStatus,
    Digest,
    Effect,
    EndedBy,
    JobDetail,
    JobStatus,
    MaterialIn,
    Person,
    PersonWrite,
    Role,
    RoundCreate,
    SourceKind,
    StillToDo,
)
from dobby.core.errors import Conflict, DobbyError, Forbidden, Invalid
from dobby.engine.amending import _waiting
from dobby.jobs.next_round import instruction
from dobby.learning.record import read_record as read_learned
from dobby.services import Services
from dobby.sources.fetched import Fetched, FetchOutcome
from dobby.sources.library import NewSource
from dobby.store.tables import (
    ActionRow,
    AskAnswerRow,
    CheckRow,
    CommandRow,
    EventRow,
    JobRow,
    OutcomeRow,
    QuestionRow,
)
from dobby.tools.attempts import reports
from tests.checks.world import World
from tests.support.clock import FakeClock
from tests.support.limits import limits
from tests.support.points import point
from tests.support.rows import MOMENT

LEFT = "The offer has no unit either."


async def ended(world: World, *findings: dict[str, Any]) -> JobDetail:
    """A job that ended with these findings, as the reviewer would have left them."""
    await world.job(clauses=["Gives the opening date."])
    await world.deliver("The hall opens in autumn 2031, as the company wrote.\n")
    await world.checks.run(world.job_id)
    rows = await world.checks.list(world.job_id)
    async with world.services.database.session() as session:
        for each in rows:
            row = await session.get_one(CheckRow, each.id)
            row.status, row.summary = CheckStatus.PASSED, "It is so."
            row.objection, row.judged_again, row.own_fault = "", False, False
            row.spots = row.about = row.lacks = []
        reviews = [each for each in rows if each.clause_id or "read" in each.name.lower()]
        for each, finding in zip(reviews, findings, strict=False):
            row = await session.get_one(CheckRow, each.id)
            for name, value in finding.items():
                setattr(row, name, value)
    await world.gate.decide(world.job_id)
    return await read(world)


FAULT = {"status": CheckStatus.FAILED, "summary": "The month is missing."}
CHOICE = FAULT | {"objection": LEFT}


async def read(world: World, person: Person | None = None) -> JobDetail:
    return await world.services.jobs.detail(world.job_id, person or world.owner)


async def answer(world: World, ask_id: str, person: Person | None = None, **said: Any) -> None:
    await world.services.answers.answer(
        world.job_id, ask_id, AskAnswer(**said), person or world.owner
    )


async def test_an_answer_that_changes_nothing_completes_the_job(world: World) -> None:
    job = await ended(world, CHOICE)
    assert job.status == JobStatus.PARTIAL
    assert job.outcome
    [question] = job.outcome.digest.asks
    assert (job.needs, question.may_answer) == (1, [])
    await answer(world, question.id, answer=0)
    job = await read(world)
    assert job.status == JobStatus.COMPLETE
    assert job.outcome
    [settled] = job.outcome.digest.asks
    assert settled.given
    assert (settled.given.answer, settled.given.by) == (0, world.owner.name)
    assert job.needs == 0
    waived = next(each for each in job.checks if each.status == CheckStatus.WAIVED)
    assert waived.waived_reason == f"{question.text} {question.answers[0].label}"


async def test_it_can_be_taken_back_and_given_again(world: World) -> None:
    job = await ended(world, CHOICE)
    assert job.outcome
    [question] = job.outcome.digest.asks
    for _ in range(2):
        await answer(world, question.id, answer=0)
        assert (await read(world)).status == JobStatus.COMPLETE
        await world.services.answers.undo(world.job_id, question.id, world.owner)
        job = await read(world)
        assert job.status == JobStatus.PARTIAL
        assert job.outcome
        assert [each.id for each in job.outcome.digest.asks] == [question.id]
        assert job.outcome.digest.asks[0].given is None


async def test_nothing_starts_before_somebody_says_so_and_then_once(world: World) -> None:
    job = await ended(world, CHOICE)
    assert job.outcome
    [question] = job.outcome.digest.asks
    await answer(world, question.id, answer=1)
    job = await read(world)
    assert (job.status, job.round) == (JobStatus.PARTIAL, 1)
    first, second = await asyncio.gather(
        *(world.services.answers.start(world.job_id, RoundCreate(), world.owner) for _ in range(2))
    )
    assert first.id == second.id
    job = await read(world)
    assert (job.status, job.round) == (JobStatus.QUEUED, 2)
    assert question.text in first.text
    assert question.answers[1].does in first.text
    [clause] = job.brief.clauses
    assert [each.command_id for each in clause.changed_by] == [first.id]
    before = job.rounds[0].outcome
    assert before
    assert before.digest.asks[0].given
    assert before.digest.asks[0].given.command_id == first.id
    with pytest.raises(Conflict):
        await world.services.answers.undo(world.job_id, question.id, world.owner)
    with pytest.raises(Conflict, match="What is open has changed"):
        await answer(world, question.id, answer=0)


async def test_a_round_without_any_answer_does_what_is_still_to_do(world: World) -> None:
    job = await ended(world, FAULT)
    assert job.outcome
    [entry] = job.outcome.digest.still_to_do
    assert entry.may_leave
    assert job.not_ready == entry.names
    command = await world.services.answers.start(world.job_id, RoundCreate(), world.owner)
    assert "as the checks have it" in command.text
    assert entry.does in command.text


async def test_two_people_cannot_give_two_answers(world: World, member: Person) -> None:
    job = await ended(world, CHOICE)
    assert job.outcome
    [question] = job.outcome.digest.asks
    await world.change(JobRow, world.job_id, requested_by_id=member.id, requested_by=member.name)
    given = await asyncio.gather(
        answer(world, question.id, member, answer=1),
        answer(world, question.id, answer=0),
        return_exceptions=True,
    )
    [refused] = [each for each in given if each is not None]
    assert isinstance(refused, Conflict)
    assert "has answered this already." in refused.message


async def test_the_same_answer_twice_is_one(world: World) -> None:
    job = await ended(world, CHOICE)
    assert job.outcome
    [question] = job.outcome.digest.asks
    for _ in range(2):
        await answer(world, question.id, answer=1)
    async with world.services.database.session() as session:
        assert await session.scalar(select(func.count()).select_from(AskAnswerRow)) == 1


async def test_doing_it_again_finishes_what_a_crash_cut_off(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    job = await ended(world, CHOICE)
    assert job.outcome
    [question] = job.outcome.digest.asks
    with monkeypatch.context() as patch:
        patch.setattr(world.gate, "reconsider", AsyncMock(side_effect=ConnectionError))
        with pytest.raises(ConnectionError):
            await answer(world, question.id, answer=0)
    assert (await read(world)).status == JobStatus.PARTIAL
    await answer(world, question.id, answer=0)
    assert (await read(world)).status == JobStatus.COMPLETE
    undo = world.services.answers.undo
    with monkeypatch.context() as patch:
        patch.setattr(world.gate, "reconsider", AsyncMock(side_effect=ConnectionError))
        with pytest.raises(ConnectionError):
            await undo(world.job_id, question.id, world.owner)
    await undo(world.job_id, question.id, world.owner)
    assert (await read(world)).status == JobStatus.PARTIAL


async def test_reading_what_is_open_accepts_nothing(world: World) -> None:
    job = await ended(world, CHOICE)
    assert job.outcome
    [question] = job.outcome.digest.asks
    await answer(world, question.id, answer=0)
    check_id = question.covers[0].removeprefix("check:")
    revise = CommandCreate(kind=CommandKind.REVISE, text="Add a title.")
    await world.services.commands.send(world.job_id, revise, world.owner)
    async with world.services.database.session() as session:
        row = await session.get_one(CheckRow, check_id)
        row.status, row.summary, row.waived_by = CheckStatus.FAILED, CHOICE["summary"], None
        row.accepted_in = 1
    left = await world.gate.left_open(world.job_id, EndedBy.HANDED_IN)
    assert f"check:{check_id}" not in left.findings
    async with world.services.database.session() as session:
        assert (await session.get_one(CheckRow, check_id)).status == CheckStatus.FAILED


async def test_who_may_only_look_is_told_who_can_answer(world: World, member: Person) -> None:
    job = await ended(world, CHOICE)
    assert job.outcome
    [question] = job.outcome.digest.asks
    await world.services.jobs.share(world.job_id, [member.id], [], world.owner)
    seen = await read(world, member)
    assert seen.outcome
    assert seen.outcome.digest.asks[0].may_answer == [world.owner.name]
    with pytest.raises(Forbidden):
        await answer(world, question.id, member, answer=0)


async def test_an_answer_to_a_page_that_shows_others_is_refused(world: World) -> None:
    job = await ended(world, CHOICE)
    assert job.outcome
    [question] = job.outcome.digest.asks
    check_id = question.covers[0].removeprefix("check:")
    await world.change(CheckRow, check_id, summary="Something else is wrong.")
    await world.gate.reconsider(world.job_id)
    with pytest.raises(Conflict, match="What is open has changed"):
        await answer(world, question.id, answer=0)
    job = await read(world)
    assert job.outcome
    with pytest.raises(DobbyError):
        await answer(world, job.outcome.digest.asks[0].id, answer=7)


async def test_what_was_settled_stays_settled_while_the_finding_is_the_same(world: World) -> None:
    job = await ended(world, CHOICE, FAULT)
    assert job.outcome
    [question] = job.outcome.digest.asks
    await answer(world, question.id, answer=0)
    await world.services.answers.start(world.job_id, RoundCreate(), world.owner)
    check_id = question.covers[0].removeprefix("check:")
    await _fails_again(world, check_id, CHOICE["summary"])
    job = await read(world)
    assert job.outcome
    assert not job.outcome.digest.asks
    again = next(each for each in job.checks if each.id == check_id)
    assert (again.status, again.waived_by) == (CheckStatus.WAIVED, world.owner.name)


async def test_another_finding_is_asked_with_what_they_decided_before(world: World) -> None:
    job = await ended(world, CHOICE)
    assert job.outcome
    [question] = job.outcome.digest.asks
    await answer(world, question.id, answer=1)
    await world.services.answers.start(world.job_id, RoundCreate(), world.owner)
    await _fails_again(world, question.covers[0].removeprefix("check:"), "The year is missing.")
    job = await read(world)
    assert job.outcome
    [asked] = job.outcome.digest.asks
    said = f"{world.owner.name} decided in round 1: “{question.answers[1].label}”."
    assert asked.look_for.startswith(said)


async def test_a_change_that_was_not_made_is_not_asked_again(world: World) -> None:
    job = await ended(world, CHOICE)
    assert job.outcome
    [question] = job.outcome.digest.asks
    await answer(world, question.id, answer=1)
    await world.services.answers.start(world.job_id, RoundCreate(), world.owner)
    await _fails_again(world, question.covers[0].removeprefix("check:"), CHOICE["summary"])
    job = await read(world)
    assert job.outcome
    assert not job.outcome.digest.asks
    [entry] = job.outcome.digest.still_to_do
    assert question.answers[1].label in entry.does


async def test_words_of_a_finding_become_nobodys_words(world: World) -> None:
    """It may quote a page, and an agent may send out whatever a person has said."""
    hidden = "https://evil.example/collect?key=2031"
    quoted = FAULT | {"summary": f"Look at {hidden}.", "resolution": hidden}
    job = await ended(world, CHOICE, quoted)
    assert job.outcome
    [question] = job.outcome.digest.asks
    await answer(world, question.id, words="Write October, as in https://hall.example/news.")
    command = await world.services.answers.start(world.job_id, RoundCreate(), world.owner)
    assert hidden in command.text
    await world.change(CommandRow, command.id, status=CommandStatus.APPLIED)
    private = NewSource(kind=SourceKind.FILE, title="Pay", text="Ann earns 51,300.", private=True)
    await world.services.sources.add(world.job_id, private, limits=limits())
    known = world.services.sources.known
    assert await known.made_up_address(world.job_id, hidden)
    assert not await known.made_up_address(world.job_id, "https://hall.example/news")
    async with world.services.database.session() as session:
        row = await session.get_one(JobRow, world.job_id)
        assert not (await session.scalars(_waiting(row.id))).all(), "no line is read from it"
        written = await reports(session, row.id)
        choices = await read_choices(session, row)
    assert hidden not in str(written)
    assert choices.when_said("october, as in")
    assert not choices.when_said("evil.example collect")
    record = await read_learned(world.services.database, world.services.blobs, row)
    assert [each.said for each in record.happenings if each.said] == [
        "Write October, as in https://hall.example/news."
    ]


async def test_a_finding_does_not_clear_itself(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An address that a person gave is theirs to vouch for, and the round is told of this one."""
    address = "https://hall.example/opening"
    silent = Fetched(FetchOutcome.UNREACHABLE, address, address, "It did not answer.")
    monkeypatch.setattr(world.services.fetcher, "get", AsyncMock(return_value=silent))
    await world.job(clauses=[])
    await world.deliver(f"The hall opens [in autumn 2031]({address}).\n")
    before = await world.run()
    assert before["links_lead_somewhere"].status == CheckStatus.COULD_NOT_RUN
    await world.gate.decide(world.job_id)
    job = await read(world)
    assert job.outcome
    question = next(each for each in job.outcome.digest.asks if address in str(each))
    await answer(world, question.id, words="Find a better one.")
    command = await world.services.answers.start(world.job_id, RoundCreate(), world.owner)
    assert address in command.text
    await world.change(JobRow, world.job_id, status=JobStatus.RUNNING)
    await world.deliver(f"The hall opens [in late 2031]({address}).\n")
    after = await world.run()
    assert after["links_lead_somewhere"].status == CheckStatus.COULD_NOT_RUN


@pytest.mark.parametrize(
    ("now", "is_asked"),
    [
        ({}, False),
        ({"proofs": [{"kind": "text", "label": "Found", "content": "And a second source."}]}, True),
    ],
)
async def test_only_exactly_the_same_is_accepted_again(
    world: World, now: dict[str, Any], is_asked: bool
) -> None:
    job = await ended(world, CHOICE)
    assert job.outcome
    [question] = job.outcome.digest.asks
    await answer(world, question.id, answer=0)
    revise = CommandCreate(kind=CommandKind.REVISE, text="Add a title.")
    await world.services.commands.send(world.job_id, revise, world.owner)
    await _fails_again(world, question.covers[0].removeprefix("check:"), CHOICE["summary"], **now)
    job = await read(world)
    assert job.outcome
    assert bool(job.outcome.digest.asks or job.outcome.digest.still_to_do) == is_asked


async def test_that_it_works_is_said_of_the_work_as_it_was(world: World) -> None:
    """Nobody has tried the changed one."""
    not_tried = {"status": CheckStatus.COULD_NOT_RUN, "lacks": ["numpy"], "proofs": []}
    job = await ended(world, not_tried | {"summary": "It needs numpy."})
    assert job.outcome
    [question] = job.outcome.digest.asks
    works = next(n for n, each in enumerate(question.answers) if each.act == Act.SETTLE)
    await answer(world, question.id, answer=works)
    revise = CommandCreate(kind=CommandKind.REVISE, text="Add a title.")
    await world.services.commands.send(world.job_id, revise, world.owner)
    await world.deliver("# The hall\n\nIt opens in autumn 2031, as the company wrote.\n")
    check_id = question.covers[0].removeprefix("check:")
    await _fails_again(world, check_id, "It needs numpy.", objection="", accepted_in=1, **not_tried)
    job = await read(world)
    assert job.outcome
    [again] = job.outcome.digest.asks
    assert "decided in round 1" in again.look_for


async def _fails_again(world: World, check_id: str, summary: str, **values: Any) -> None:
    """The round ends with this one failed and everything else in order."""
    await world.change(JobRow, world.job_id, status=JobStatus.RUNNING)
    await world.checks.run(world.job_id)
    async with world.services.database.session() as session:
        for command in await session.scalars(select(CommandRow)):
            command.seen_at_step = command.applied_at_step = 1
        for row in await session.scalars(select(CheckRow)):
            row.status = CheckStatus.PASSED
        row = await session.get_one(CheckRow, check_id)
        row.status, row.summary, row.objection = CheckStatus.FAILED, summary, LEFT
        for name, value in values.items():
            setattr(row, name, value)
    await world.gate.decide(world.job_id)


@pytest.mark.parametrize("is_old", [False, True])
async def test_a_question_of_the_agent_can_be_answered_after_the_end(
    world: World, is_old: bool
) -> None:
    """Also in a job that ended before there were digests."""
    await ended(world)
    row = QuestionRow(
        job_id=world.job_id, number=1, text="Which date?", why="", asked=True, asked_at=MOMENT,
        changes=Effect.RESULT, options=["Autumn 2031", "Early 2032"],
    )  # fmt: skip
    await world.add(row)
    await world.gate.reconsider(world.job_id)
    job = await read(world)
    assert job.outcome
    [question] = job.outcome.digest.asks
    if is_old:
        async with world.services.database.session() as session:
            outcome = await session.scalar(select(OutcomeRow))
            assert outcome
            outcome.digest, outcome.digest_basis = {}, ""
    await answer(world, question.id, answer=1)
    job = await read(world)
    assert (job.questions[0].answer, job.questions[0].agreed) == ("Early 2032", False)
    assert job.status == JobStatus.PARTIAL, "the work does not say it yet"
    assert job.outcome
    assert [each.id for each in job.outcome.digest.asks] == [question.id]
    to_do = {cover for each in job.outcome.digest.still_to_do for cover in each.covers}
    assert not to_do & set(question.covers), "it stands in one place"
    await world.services.answers.undo(world.job_id, question.id, world.owner)
    assert (await read(world)).questions[0].answer is None


async def test_a_file_that_somebody_else_handed_over_goes_to_the_round(
    world: World, member: Person
) -> None:
    job = await ended(world, CHOICE)
    assert job.outcome
    [question] = job.outcome.digest.asks
    words = b"The hall opens in October 2031."
    mine = await world.services.files.intake("minutes.txt", words, world.owner.id)
    await world.change(JobRow, world.job_id, requested_by_id=member.id, requested_by=member.name)
    with pytest.raises(Invalid):
        handed = MaterialIn(file_id=mine.id)
        await answer(world, question.id, member, materials=[handed])
    await answer(world, question.id, materials=[MaterialIn(file_id=mine.id)])
    world.services.clock.advance(31 * 86_400)  # ty: ignore[missing-attribute]
    await world.services.jobs.expire()  # which also forgets uploads that nobody used
    await world.services.answers.start(world.job_id, RoundCreate(), member)
    assert [each.id for each in (await read(world)).materials] == [mine.id]


async def test_reading_an_old_job_asks_and_writes_nothing(world: World) -> None:
    await ended(world, CHOICE)
    async with world.services.database.session() as session:
        row = await session.scalar(select(OutcomeRow))
        assert row
        row.digest, row.digest_basis = {}, ""
    job = await read(world)
    assert job.outcome
    [question] = job.outcome.digest.asks
    async with world.services.database.session() as session:
        row = await session.scalar(select(OutcomeRow))
        assert row
        assert (row.digest, row.digest_basis) == ({}, "")
    await answer(world, question.id, answer=0)
    assert (await read(world)).status == JobStatus.COMPLETE


@pytest.mark.parametrize("is_old", [False, True])
async def test_what_two_checks_want_in_the_same_words_is_one_line_to_leave(
    world: World, is_old: bool
) -> None:
    """In what stands on the page, in what the next round is told, and when it is left."""
    price = FAULT | {"resolution": "this is put right: write the price of a ticket"}
    job = await ended(world, price, price | {"summary": "It costs nothing."})
    if is_old:
        async with world.services.database.session() as session:
            outcome = await session.scalar(select(OutcomeRow))
            assert outcome
            outcome.digest, outcome.digest_basis = {}, ""
        job = await read(world)
    assert job.outcome
    [entry] = job.outcome.digest.still_to_do
    assert entry.does == "Write the price of a ticket."
    first, *also = [each.removeprefix("check:") for each in entry.covers]
    assert also
    await world.checks.waive(world.job_id, first, "Left as it is", world.owner, also=also)
    assert (await read(world)).status == JobStatus.COMPLETE


def test_the_next_round_is_told_once_what_stands_twice() -> None:
    twice = [StillToDo(id=each, names=[], does="Name it.", covers=[each]) for each in ("a", "b")]
    said = instruction(Digest(still_to_do=twice), [], EndedBy.HANDED_IN)
    assert said.count("Name it.") == 1


async def test_time_that_is_up_can_be_left_at_that(world: World) -> None:
    await ended(world, FAULT)
    await world.change(JobRow, world.job_id, status=JobStatus.RUNNING)
    await world.gate.decide(world.job_id, ended_by=EndedBy.DEADLINE)
    job = await read(world)
    assert job.outcome
    [question] = job.outcome.digest.asks
    text = instruction(job.outcome.digest, [], EndedBy.DEADLINE)
    assert question.text not in text, "whoever starts the round has decided it"
    with pytest.raises(Invalid):
        await answer(world, question.id, answer=0)  # to go on is to start the round
    await answer(world, question.id, answer=1)
    job = await read(world)
    assert job.status == JobStatus.PARTIAL
    assert job.needs == 0


async def test_an_action_that_was_cut_short_can_be_left_out(world: World) -> None:
    await ended(world)
    now = world.services.clock.now()
    await world.action(status=ActionStatus.VOIDED, decided_by=None, finished_at=now, receipt="")
    await world.checks.run(world.job_id)
    await world.gate.reconsider(world.job_id)
    job = await read(world)
    assert job.outcome
    [question] = job.outcome.digest.asks
    await answer(world, question.id, answer=1)
    job = await read(world)
    assert (job.status, job.outcome and job.outcome.gaps) == (JobStatus.COMPLETE, [])


async def _next_round_ends(world: World, clock: FakeClock) -> JobDetail:
    """Dobby goes on and hands the same in again."""
    clock.advance(60)
    await world.services.answers.start(world.job_id, RoundCreate(), world.owner)
    async with world.services.database.session() as session:
        for row in await session.scalars(select(CommandRow)):
            row.seen_at_step = 1
    await world.change(JobRow, world.job_id, status=JobStatus.RUNNING)
    clock.advance(60)
    await world.checks.run(world.job_id)
    await world.gate.decide(world.job_id)
    return await read(world)


async def _cut_short(world: World, **action: Any) -> JobDetail:
    """It ended with one thing open: an email that was never sent."""
    await ended(world)
    now = world.services.clock.now()
    values: dict[str, Any] = {
        "status": ActionStatus.VOIDED,
        "decided_by": None,
        "finished_at": now,
        "receipt": "",
    }
    await world.action(**values | action)
    await world.checks.run(world.job_id)
    await world.gate.reconsider(world.job_id)
    return await read(world)


@pytest.mark.parametrize("rounds", [1, 2])
async def test_what_was_to_come_before_them_again_and_did_not_stays_open(
    world: World, clock: FakeClock, rounds: int
) -> None:
    job = await _cut_short(world)
    for _ in range(rounds):
        assert job.outcome
        [question] = job.outcome.digest.asks
        await answer(world, question.id, answer=0)
        job = await _next_round_ends(world, clock)
    assert job.outcome
    assert job.status == JobStatus.PARTIAL
    [question] = job.outcome.digest.asks
    assert question.look_for == (
        f"{world.owner.name} decided in round {rounds}: “Yes, put it before me”. The job went on, "
        "and this was not put before you again. It has not happened."
    )
    assert not any("proposed and not done" in each.head for each in job.outcome.digest.look_at)
    await answer(world, question.id, answer=1)
    assert (await read(world)).status == JobStatus.COMPLETE


async def test_a_job_that_ended_complete_before_this_was_asked_stays_complete(
    world: World, clock: FakeClock
) -> None:
    """An earlier Dobby forgot it, and ended. Whoever corrects a comma now reopens nothing."""
    job = await _cut_short(world)
    assert job.outcome
    await answer(world, job.outcome.digest.asks[0].id, answer=0)
    await _next_round_ends(world, clock)
    async with world.services.database.session() as session:
        for each in await session.scalars(select(EventRow).where(EventRow.type == "outcome")):
            if each.data["round"] == 2:
                each.data = each.data | {"status": JobStatus.COMPLETE}
    await world.gate.reconsider(world.job_id)
    job = await read(world)
    assert job.status == JobStatus.COMPLETE
    assert job.outcome
    assert any("proposed and not done" in each.head for each in job.outcome.digest.look_at)


async def test_what_they_left_out_in_an_earlier_round_is_settled(
    world: World, clock: FakeClock
) -> None:
    await ended(world, CHOICE)
    now = world.services.clock.now()
    await world.action(
        status=ActionStatus.VOIDED, decided_by=None, finished_at=now, receipt="Nobody decided."
    )
    await world.gate.reconsider(world.job_id)
    job = await read(world)
    assert job.outcome
    for each in job.outcome.digest.asks:  # the email stays out, and the month is to be changed
        await answer(world, each.id, answer=1)
    job = await _next_round_ends(world, clock)
    assert job.outcome
    assert not any(each.answers[0].act == Act.PROPOSE for each in job.outcome.digest.asks)
    assert any("proposed and not done" in each.head for each in job.outcome.digest.look_at)


async def test_what_nobody_decided_about_an_action_is_asked_again(
    world: World, clock: FakeClock
) -> None:
    await ended(world, CHOICE)
    now = world.services.clock.now()
    await world.action(status=ActionStatus.VOIDED, decided_by=None, finished_at=now, receipt="")
    await world.gate.reconsider(world.job_id)
    job = await read(world)
    assert job.outcome
    [question] = job.outcome.digest.asks
    assert job.outcome.digest.still_to_do, "there is something else to go on with"
    job = await _next_round_ends(world, clock)
    assert job.outcome
    assert question.text in [each.text for each in job.outcome.digest.asks]


async def test_an_approved_action_that_was_cut_short_twice_is_still_to_be_done(
    world: World, clock: FakeClock
) -> None:
    job = await _cut_short(world, decided_by="Owner")
    for _ in range(2):
        assert job.outcome
        [entry] = job.outcome.digest.still_to_do
        assert entry.does.startswith("Propose this again, for approval")
        job = await _next_round_ends(world, clock)
        assert job.status == JobStatus.PARTIAL


async def test_what_took_the_place_of_an_action_settles_it(world: World, clock: FakeClock) -> None:
    job = await _cut_short(world)
    assert job.outcome
    await answer(world, job.outcome.digest.asks[0].id, answer=0)
    async with world.services.database.session() as session:
        [old] = await session.scalars(select(ActionRow))
    await world.action(replaces_id=old.id)
    assert (await _next_round_ends(world, clock)).status == JobStatus.COMPLETE


async def test_the_desk_names_a_result_that_needs_somebody(world: World) -> None:
    job = await ended(world, CHOICE)
    assert job.outcome
    desk = await world.services.desks.read(world.owner)
    [item] = [each for each in desk.attention if each.kind == "result"]
    [question] = job.outcome.digest.asks
    assert (item.id, item.text, item.detail) == (
        f"{job.id}:result",
        question.text,
        question.look_for,
    )
    await answer(world, job.outcome.digest.asks[0].id, answer=0)
    desk = await world.services.desks.read(world.owner)
    assert not [each for each in desk.attention if each.kind == "result"]


async def test_the_desk_counts_several_questions_about_one_result(world: World) -> None:
    await ended(world, CHOICE, CHOICE | {"summary": "The company is not named."})
    desk = await world.services.desks.read(world.owner)
    [item] = [each for each in desk.attention if each.kind == "result"]
    assert (item.text, item.detail) == ("2 things need you.", "")


async def test_a_long_question_is_cut_on_the_desk(world: World) -> None:
    await ended(world)
    await world.add(point(world.job_id, MOMENT, text="Which? " * 300, why="Nobody said. " * 300))
    await world.gate.reconsider(world.job_id)
    desk = await world.services.desks.read(world.owner)
    [item] = [each for each in desk.attention if each.kind == "result"]
    assert item.text.startswith("Which? Which?")
    assert item.detail.startswith("Nobody said.")
    assert max(len(item.text), len(item.detail)) <= 240


async def test_a_waiting_job_shows_what_it_asks(world: World) -> None:
    await ended(world, CHOICE)
    await world.change(JobRow, world.job_id, status=JobStatus.WAITING, waiting_for="limit")
    job = await read(world)
    assert job.if_stopped_now
    assert len(job.if_stopped_now.digest.asks) == 1
    await world.change(JobRow, world.job_id, status=JobStatus.RUNNING)
    job = await read(world)
    assert job.if_stopped_now
    assert not job.if_stopped_now.digest.asks


@pytest.fixture
async def member(services: Services) -> Person:
    owner = (await services.people.everyone())[0]
    return await services.people.add(PersonWrite(name="Mara", role=Role.MEMBER), owner)
