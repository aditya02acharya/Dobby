"""The first page: what needs this person, what changed, and what it takes to read it."""

from collections.abc import Generator
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import event, select

from dobby.contract import (
    ActionStatus,
    CheckMethod,
    CheckStatus,
    ClauseOrigin,
    DeliverableKind,
    JobMode,
    JobStatus,
    MemoryKind,
    MemoryStatus,
    StandingWrite,
    Trigger,
    TriggerKind,
    Verb,
)
from dobby.jobs.state import move
from dobby.standing.ending import Endings
from dobby.store.tables import (
    ActionRow,
    CheckRow,
    ClauseRow,
    DayBudgetRow,
    DeliverableRow,
    JobBudgetRow,
    JobGrantRow,
    JobRow,
    MemoryRow,
    OutcomeRow,
    QuestionRow,
    StandingWorkRow,
    TrialRow,
)
from tests.support.company import add_job
from tests.support.points import point

HOUR = 3600


async def put(services, *rows) -> None:
    async with services.database.session() as session:
        for row in rows:
            session.add(row)
            await session.flush()


def question(services, job: JobRow, number: int = 1, **values) -> QuestionRow:
    return point(job.id, services.clock.now(), number, **values)


def action(services, job: JobRow, status: ActionStatus = ActionStatus.PROPOSED) -> ActionRow:
    return ActionRow(
        job_id=job.id,
        tool="send_email",
        verb=Verb.SHARE,
        title="Send the offer",
        destination="a@example.com",
        canonical=b'{"payload": {}}',
        fingerprint="f",
        status=status,
        proposed_at=services.clock.now(),
    )


@contextmanager
def counted(services) -> Generator[list[str]]:
    """The statements sent to the database meanwhile."""
    sent: list[str] = []

    def note(_conn, _cursor, statement: str, *_: object) -> None:
        sent.append(statement)

    engine = services.database.engine.sync_engine
    event.listen(engine, "before_cursor_execute", note)
    try:
        yield sent
    finally:
        event.remove(engine, "before_cursor_execute", note)


async def busy_job(services, person) -> JobRow:
    """A job with something of everything."""
    job = await add_job(services, person)
    now = services.clock.now()
    async with services.database.session() as session:
        row = await session.get_one(JobRow, job.id)
        await move(session, services.events, row, JobStatus.RUNNING, at=now)
        met, open_ = (
            ClauseRow(job_id=job.id, number=n, text="Line", origin=ClauseOrigin.READ)
            for n in (1, 2)
        )
        session.add_all([met, open_])
        await session.flush()
        for clause, status in ((met, CheckStatus.PASSED), (open_, CheckStatus.FAILED)):
            session.add(
                CheckRow(
                    job_id=job.id,
                    runner="r",
                    name="Check",
                    method=CheckMethod.CODE,
                    status=status,
                    clause_id=clause.id,
                    created_at=now,
                )
            )
        session.add(
            DeliverableRow(
                job_id=job.id,
                kind=DeliverableKind.DOCUMENT,
                title="Offer comparison",
                filename="offers.md",
                media_type="text/markdown",
                created_at=now,
            )
        )
        session.add(JobBudgetRow(job_id=job.id, spent_usd=Decimal("0.25")))
        session.add(question(services, job))
    return job


async def test_a_card_sums_up_the_records(services, people, model):
    job = await busy_job(services, people["Ann"])
    card = await services.jobs.card(job.id)
    assert (card.clauses_met, card.clauses_total, card.failed_checks) == (1, 2, 1)
    assert (card.needs, card.spent_usd) == (1, Decimal("0.25"))
    assert card.deliverable_kinds == [DeliverableKind.DOCUMENT]


async def test_the_desk_costs_the_same_for_one_job_and_for_many(services, people, model):
    await busy_job(services, people["Ann"])
    with counted(services) as few:
        await services.desks.read(people["Ann"])
    for _ in range(9):
        await busy_job(services, people["Ann"])
    with counted(services) as many:
        desk = await services.desks.read(people["Ann"])
    assert len(desk.running) == 10
    assert len(many) == len(few)
    with counted(services) as listed:
        assert len(await services.jobs.find(people["Ann"], limit=10)) == 10
    assert len(listed) < 12


async def test_what_waited_longest_comes_first_and_what_was_only_noted_not_at_all(
    services, people, model
):
    ann = people["Ann"]
    waiting = await add_job(services, ann, status=JobStatus.WAITING, waiting_for="question")
    await put(services, question(services, waiting, assumption="2025"))
    services.clock.advance(HOUR)
    noted = question(services, waiting, 2, assumption="A page", asked=False)
    replaced = question(services, waiting, 3, assumption="Two", replaced_by=noted.id)
    await put(services, question(services, waiting, 4), noted, replaced)
    services.clock.advance(HOUR)
    late = await add_job(
        services, ann, status=JobStatus.WAITING, waiting_for="limit", activity="$1 is used up."
    )
    found = (await services.desks.read(ann)).attention
    assert [(item.kind, item.question and item.question.number) for item in found] == [
        ("question", 1),
        ("question", 4),
        ("limit", None),
    ]
    assert (found[2].job_id, found[2].detail) == (late.id, "$1 is used up.")
    assert (await services.jobs.card(waiting.id)).needs == 2


async def test_everyone_sees_what_only_they_can_decide(services, people, model):
    ann = people["Ann"]
    job = await add_job(services, ann, status=JobStatus.WAITING, waiting_for="approval")
    grants = [
        JobGrantRow(job_id=job.id, person_id=people["Pat"].id, can_approve=True),
        JobGrantRow(job_id=job.id, person_id=people["Vic"].id),
    ]
    await put(services, *grants, question(services, job), action(services, job))

    async def kinds(name: str) -> set[str]:
        return {item.kind for item in (await services.desks.read(people[name])).attention}

    assert await kinds("Ann") == {"question"}
    assert await kinds("Pat") == {"approval"}
    assert await kinds("Olga") == {"question", "approval"}
    assert await kinds("Vic") == set()
    assert await kinds("Pia") == set()
    [approval] = (await services.desks.read(people["Pat"])).attention
    assert approval.action.title == "Send the offer"


async def test_an_action_nobody_knows_about_stays_even_after_the_job(services, people, model):
    job = await add_job(services, people["Ann"], status=JobStatus.PARTIAL)
    await put(services, action(services, job, ActionStatus.UNKNOWN), action(services, job))
    [item] = (await services.desks.read(people["Ann"])).attention
    assert item.kind == "unknown_action"
    assert "may or may not" in item.text


async def test_a_lesson_is_offered_once_it_proved_itself(services, people, model):
    now = services.clock.now()
    proven, unproven = (
        MemoryRow(
            kind=MemoryKind.METHOD,
            status=MemoryStatus.CANDIDATE,
            text=text,
            origin="job",
            created_at=now,
            updated_at=now,
        )
        for text in ("Check the date first", "Guess")
    )
    await put(services, proven, unproven)
    await put(
        services,
        TrialRow(subject=proven.id, status="done", conclusion="better", at=now, finished_at=now),
        TrialRow(subject=unproven.id, status="done", conclusion="worse", at=now, finished_at=now),
    )
    [item] = (await services.desks.read(people["Olga"])).attention
    assert (item.kind, item.text) == ("lesson", "Check the date first")
    assert (await services.desks.read(people["Ann"])).attention == []


async def end(services, job: JobRow, status: JobStatus, headline: str) -> None:
    now = services.clock.now()
    async with services.database.session() as session:
        row = await session.get_one(JobRow, job.id)
        await move(session, services.events, row, status, at=now)
        row.headline = headline
        session.add(
            OutcomeRow(
                job_id=job.id, round=row.round, status=status, headline=headline, decided_at=now
            )
        )


async def test_a_job_that_ended_is_unread_until_the_desk_was_seen(services, people, model):
    ann = people["Ann"]
    first, second = [await add_job(services, ann, title=title) for title in ("A", "B")]
    await end(services, first, JobStatus.COMPLETE, "Oslo is cheaper.")
    assert [card.unread for card in (await services.desks.read(ann)).finished] == [True]
    services.clock.advance(1)
    await services.desks.seen(ann)
    services.clock.advance(HOUR)
    await end(services, second, JobStatus.BLOCKED, "The site asks for a password.")
    finished = (await services.desks.read(ann)).finished
    assert [(card.title, card.unread) for card in finished] == [("B", True), ("A", False)]
    assert (await services.desks.read(people["Max"])).finished == []


async def test_paused_standing_work_is_on_the_desk_until_somebody_has_looked(
    services, people, model
):
    ann, vic, olga = people["Ann"], people["Vic"], people["Olga"]
    write = StandingWrite(
        title="Fares",
        request="Look up the fares.",
        trigger=Trigger(kind=TriggerKind.CRON, cron="0 7 * * *"),
        recipients=[vic.id],
    )
    work = await services.standing.add(write, ann)
    assert (await services.desks.read(ann)).attention == []
    async with services.database.session() as session:
        row = await session.get_one(StandingWorkRow, work.id)
        await Endings(services.events).pause(
            session, row, "Three runs in a row waited.", services.clock.now()
        )
    for person, may_answer in ((ann, True), (olga, True), (vic, False)):
        [item] = (await services.desks.read(person)).attention
        assert (item.kind, item.id, item.may_answer) == ("standing", work.id, may_answer)
        assert (item.text, item.detail) == (
            "Fares is paused.",
            "Paused: Three runs in a row waited.",
        )
    await services.standing.change(work.id, write.model_copy(update={"active": False}), ann)
    assert (await services.desks.read(olga)).attention == []


async def test_typical_cost_needs_five_finished_jobs(services, people, model):
    async def finished(cost: str, **changes) -> None:
        job = await add_job(
            services,
            people["Ann"],
            **{"status": JobStatus.COMPLETE, "finished_at": services.clock.now()}
            | {"working_seconds": 600.0}
            | changes,
        )
        await put(services, JobBudgetRow(job_id=job.id, spent_usd=Decimal(cost)))

    for cost in ("1", "2", "3", "4"):
        await finished(cost)
    await finished("0.01", mode=JobMode.DIRECT)
    await finished("9", status=JobStatus.BLOCKED)
    assert (await services.desks.read(people["Ann"])).typical is None
    await finished("20")
    typical = (await services.desks.read(people["Ann"])).typical
    assert (typical.jobs, typical.median_usd, typical.high_usd) == (5, 3, 20)
    assert typical.median_minutes == 10


async def test_the_day_is_the_one_of_the_organisation(services, people, model):
    today = services.clock.now().date()
    await put(
        services,
        DayBudgetRow(day=today, spent_usd=Decimal(2), reserved_usd=Decimal(1)),
        DayBudgetRow(day=today - timedelta(days=1), spent_usd=Decimal(9)),
    )
    assert (await services.desks.read(people["Ann"])).day_spent_usd == 3


async def test_it_says_whether_a_job_could_start(services, people):
    desk = await services.desks.read(people["Ann"])
    assert (desk.ready, desk.demo) == (False, False)


async def test_it_is_ready_once_a_model_is_chosen(services, people, model):
    assert (await services.desks.read(people["Ann"])).ready


async def test_a_card_does_not_count_checks_of_an_older_text(services, people, model):
    job = await busy_job(services, people["Ann"])
    async with services.database.session() as session:
        row = await session.scalar(select(DeliverableRow).where(DeliverableRow.job_id == job.id))
        passed = await session.scalar(
            select(CheckRow).where(CheckRow.job_id == job.id, CheckRow.status == CheckStatus.PASSED)
        )
        passed.deliverable_id, passed.ran_at = row.id, services.clock.now()
    assert (await services.jobs.card(job.id)).clauses_met == 1
    services.clock.advance(60)
    await services.deliverables.write(job.id, row.id, b"Quite another text.")
    async with services.database.session() as session:  # as before the checks are planned again
        (await session.get_one(CheckRow, passed.id)).status = CheckStatus.PASSED
    assert (await services.jobs.card(job.id)).clauses_met == 0


async def test_only_the_job_itself_carries_a_long_request_in_full(services, people, model):
    job = await add_job(services, people["Ann"], request="Compare them. " * 5000)
    [card] = (await services.desks.read(people["Ann"])).running
    assert len(card.request) <= 500
    assert (await services.jobs.detail(job.id)).request == job.request


async def test_a_job_that_ended_while_the_desk_was_open_is_still_unread(services, people, model):
    ann = people["Ann"]
    job = await add_job(services, ann, title="A")
    shown_at = services.clock.now()  # the desk is read, and shows it under way
    services.clock.advance(60)
    await end(services, job, JobStatus.COMPLETE, "Oslo is cheaper.")
    services.clock.advance(60)
    await services.desks.seen(ann, up_to=shown_at)
    assert [card.unread for card in (await services.desks.read(ann)).finished] == [True]


async def test_the_mark_never_moves_back_or_ahead_of_now(services, people, model):
    ann = people["Ann"]

    async def unread() -> list[bool]:
        return [card.unread for card in (await services.desks.read(ann)).finished]

    services.clock.advance(HOUR)
    now = services.clock.now()
    await services.desks.seen(ann, up_to=now + timedelta(days=1))
    services.clock.advance(1)
    await end(
        services, await add_job(services, ann, title="A"), JobStatus.COMPLETE, "Oslo is cheaper."
    )
    assert await unread() == [True]
    await services.desks.seen(ann)
    await services.desks.seen(ann, up_to=now - timedelta(days=1))
    assert await unread() == [False]
