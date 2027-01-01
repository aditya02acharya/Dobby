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
)
from dobby.core.errors import Conflict, DobbyError, Forbidden, Invalid
from dobby.engine.amending import _waiting
from dobby.jobs.next_round import instruction
from dobby.learning.record import read_record as read_learned
from dobby.services import Services
from dobby.sources.fetched import Fetched, FetchOutcome
from dobby.sources.library import NewSource
from dobby.store.tables import (
    AskAnswerRow,
    CheckRow,
    CommandRow,
    JobRow,
    OutcomeRow,
    QuestionRow,
)
from dobby.tools.attempts import reports
from tests.checks.world import World
from tests.support.limits import limits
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


async def test_the_desk_names_a_result_that_needs_somebody(world: World) -> None:
    job = await ended(world, CHOICE)
    assert job.outcome
    desk = await world.services.desks.read(world.owner)
    [item] = [each for each in desk.attention if each.kind == "result"]
    assert (item.id, item.text) == (f"{job.id}:result", f"One thing needs you in {job.title}")
    await answer(world, job.outcome.digest.asks[0].id, answer=0)
    desk = await world.services.desks.read(world.owner)
    assert not [each for each in desk.attention if each.kind == "result"]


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
