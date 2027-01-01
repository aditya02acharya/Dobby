"""The first page: what needs this person, what changed, and what it takes to read it."""

from collections.abc import Generator
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal

import pytest
from sqlalchemy import event, select

from dobby.contract import (
    FINAL_STATUSES,
    ActionStatus,
    CheckMethod,
    CheckStatus,
    ClauseOrigin,
    DeliverableKind,
    JobMode,
    JobStatus,
    Phase,
    StandingWrite,
    Trigger,
    TriggerKind,
    Verb,
)
from dobby.jobs.attention import needs_somebody
from dobby.standing.ending import Endings
from dobby.store.job_state import move
from dobby.store.tables import (
    ActionRow,
    CheckRow,
    ClauseRow,
    DayBudgetRow,
    DeliverableRow,
    JobBudgetRow,
    JobGrantRow,
    JobRow,
    OutcomeRow,
    QuestionRow,
    RoundRow,
    StandingWorkRow,
    TriggerDeliveryRow,
    WorkerRow,
)
from tests.support.company import MODEL, OTHER_MODEL, add_job, read_job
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
    found = (await services.desks.read(people["Ann"])).attention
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
    assert [card.unread for card in (await services.desks.read(people["Ann"])).finished] == [True]
    services.clock.advance(1)
    await services.desks.seen(ann)
    services.clock.advance(HOUR)
    await end(services, second, JobStatus.BLOCKED, "The site asks for a password.")
    finished = (await services.desks.read(people["Ann"])).finished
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
    assert (await services.desks.read(people["Ann"])).attention == []
    async with services.database.session() as session:
        row = await session.get_one(StandingWorkRow, work.id)
        await Endings(services.events).pause(
            session, row, "Three runs in a row waited.", services.clock.now()
        )
    for person, may_answer in ((ann, True), (olga, True), (vic, False)):
        [item] = (await services.desks.read(person)).attention
        assert (item.kind, item.id, item.may_answer) == ("standing", work.id, may_answer)
        assert (item.text, item.detail) == (
            "Fares was paused.",
            "Three runs in a row waited.",
        )
    await services.standing.change(work.id, write.model_copy(update={"active": False}), ann)
    assert (await services.desks.read(olga)).attention == []


def said(desk) -> list[tuple[str, str, str]]:
    return [(item.kind, item.text, item.detail) for item in desk.attention]


async def test_a_job_that_dobby_gave_up_on_is_on_the_desk_and_one_a_person_paused_is_not(
    services, people, model
):
    ann, now = people["Ann"], services.clock.now()
    why = "Something went wrong inside Dobby. It was tried 3 times."
    for number, (actor, activity) in enumerate(
        [("engine", why), ("Ann", "Paused by Ann.")], start=1
    ):
        job = await add_job(services, ann, title=f"Job {number}", failures=3, activity=activity)
        async with services.database.session() as session:
            row = await session.get_one(JobRow, job.id)
            await move(session, services.events, row, JobStatus.RUNNING, at=now)
            await move(session, services.events, row, JobStatus.PAUSED, at=now, actor=actor)
    desk = await services.desks.read(people["Ann"])
    assert said(desk) == [("fault", "Dobby stopped this job after three faults.", why)]
    assert desk.attention[0].job_title == "Job 1"
    assert (await services.desks.read(people["Max"])).attention == []


async def test_a_model_that_does_not_answer_is_said_after_half_an_hour(services, people, model):
    ann, began = people["Ann"], services.clock.now()
    why = "Dobby cannot reach Gateway A. Trying again in 8 minutes."
    wake_at = began + timedelta(days=1)
    more = {"trouble_since": began, "outages": 5, "wake_at": wake_at, "activity": why}
    more["trouble_with"] = "model"
    job = await add_job(services, ann, **more)
    services.clock.advance(29 * 60)
    assert (await services.desks.read(people["Ann"])).attention == []
    services.clock.advance(60)
    desk = await services.desks.read(people["Ann"])
    text = f"First has not answered since {began:%H:%M}. Dobby goes on trying."
    assert said(desk) == [("outage", text, why)]
    assert desk.attention[0].since == began
    services.clock.advance(24 * HOUR)
    [(_, text, _)] = said(await services.desks.read(people["Ann"]))
    assert f"since {began:%-d %B, %H:%M}." in text
    # The same model again: at once, and whatever is wrong with it is still so.
    await services.terms.change_model(job.id, MODEL, None, ann)
    assert (await read_job(services, job.id)).wake_at is None
    assert (await services.desks.read(people["Ann"])).attention != []
    await services.terms.change_model(job.id, OTHER_MODEL, None, ann)
    assert (await services.desks.read(people["Ann"])).attention == []


@pytest.mark.parametrize(
    ("missed", "phase", "kind", "who"),
    [
        ("sandbox", Phase.CHECK, "away", "The sandbox"),
        ("sandbox", Phase.WORK, "away", "The sandbox"),
        ("model", Phase.CHECK, "outage", "The model that checks the work"),
        ("", Phase.CHECK, "away", "Something that Dobby needs"),
    ],
)
async def test_the_heading_names_what_is_down(services, people, model, missed, phase, kind, who):
    ann, began = people["Ann"], services.clock.now()
    why = "The sandbox took too long to answer. Trying again in 8 minutes."
    more = {"trouble_since": began, "outages": 2, "activity": why, "phase": phase}
    more["trouble_with"] = missed
    await add_job(services, ann, review_model=OTHER_MODEL, **more)
    services.clock.advance(HOUR)
    text = f"{who} has not answered since {began:%H:%M}. Dobby goes on trying."
    assert said(await services.desks.read(people["Ann"])) == [(kind, text, why)]


async def test_a_sandbox_that_is_down_is_said_once_for_all_jobs(services, people, model):
    ann, began = people["Ann"], services.clock.now()
    down = {"trouble_with": "sandbox", "outages": 3}
    await add_job(services, ann, trouble_since=began + timedelta(minutes=5), **down)
    await add_job(services, ann, trouble_since=began, **down)
    of_model = {"trouble_with": "model", "outages": 3, "trouble_since": began}
    other = await add_job(services, ann, **of_model)
    services.clock.advance(HOUR)
    desk = await services.desks.read(people["Ann"])
    assert {item.job_id for item in desk.attention} == {None, other.id}
    [item] = [item for item in desk.attention if item.kind == "away"]
    assert (item.since, item.job_title) == (began, "")
    assert item.text == f"The sandbox has not answered since {began:%H:%M}. Dobby goes on trying."
    assert item.detail == "2 jobs wait for it, and go on by themselves once it answers."
    assert len(desk.running) == 3


async def test_another_model_does_not_bring_the_sandbox_back(services, people, model):
    ann = people["Ann"]
    more = {"trouble_since": services.clock.now(), "trouble_with": "sandbox", "outages": 2}
    job = await add_job(services, ann, **more)
    services.clock.advance(HOUR)
    await services.terms.change_model(job.id, OTHER_MODEL, None, ann)
    assert [item.kind for item in (await services.desks.read(people["Ann"])).attention] == ["away"]


async def test_it_says_since_when_no_worker_moves_anything(services, people, model):
    ann, now = people["Ann"], services.clock.now()

    async def stopped_since():
        return (await services.desks.read(people["Ann"])).stopped_since

    services.clock.advance(HOUR)
    assert await stopped_since() is None  # nothing waits for one
    await add_job(services, ann, wake_at=services.clock.now() + timedelta(hours=1))
    began = services.clock.now()
    await add_job(services, ann)
    assert await stopped_since() is None  # one may be starting just now
    services.clock.advance(41)
    assert await stopped_since() == began
    seen_at = services.clock.now()
    await put(services, WorkerRow(id="w", version="1", started_at=now, seen_at=seen_at))
    services.clock.advance(40)
    assert await stopped_since() is None
    services.clock.advance(1)
    assert await stopped_since() == seen_at


@pytest.mark.parametrize("lives", [True, False], ids=["a worker lives", "no worker"])
async def test_nothing_stands_still_unseen(services, people, model, lives):
    """Every state a job can be in: it moves by itself, a person paused it, or the desk says so."""
    olga, clock = people["Olga"], services.clock
    waits = ("question", "approval", "limit", "day_limit", "model")
    states = [(status, "", "engine") for status in JobStatus if status != JobStatus.WAITING]
    states += [(JobStatus.WAITING, waiting_for, "engine") for waiting_for in waits]
    states += [(JobStatus.PAUSED, "", "Ann")]
    jobs = []
    for status, waiting_for, actor in states:
        job = await add_job(services, people["Ann"], failures=3 * (status == JobStatus.PAUSED))
        async with services.database.session() as session:
            row = await session.get_one(JobRow, job.id)
            if status not in (JobStatus.QUEUED, JobStatus.RUNNING):
                await move(session, services.events, row, JobStatus.RUNNING, at=clock.now())
            if status != JobStatus.QUEUED:
                more = {"waiting_for": waiting_for} if waiting_for else {}
                await move(
                    session, services.events, row, status, at=clock.now(), actor=actor, **more
                )
        if waiting_for == "question":
            await put(services, question(services, job))
        elif waiting_for == "approval":
            await put(services, action(services, job))
        jobs.append((job.id, status, waiting_for, actor))
    services.clock.advance(HOUR)
    if lives:
        now = clock.now()
        await put(services, WorkerRow(id="w", version="1", started_at=now, seen_at=now))
    desk = await services.desks.read(olga)
    items = {item.job_id: item.kind for item in desk.attention}
    for job_id, status, waiting_for, actor in jobs:
        if status in FINAL_STATUSES or actor == "Ann":
            assert job_id not in items
        elif status in (JobStatus.QUEUED, JobStatus.RUNNING):
            assert (desk.stopped_since is None) == lives
        else:
            assert items[job_id] == (waiting_for or "fault")
        shown_as = items.get(job_id, "")
        async with services.database.session() as session:
            row = await session.get_one(JobRow, job_id)
            assert needs_somebody(row, clock.now(), actor) == shown_as


async def test_runs_without_news_are_not_among_what_ended(services, people, model):
    ann, now = people["Ann"], services.clock.now()
    write = StandingWrite(
        title="Fares",
        request="Look up the fares.",
        trigger=Trigger(kind=TriggerKind.CRON, cron="0 7 * * *"),
    )
    work = await services.standing.add(write, ann)
    ended = {"status": JobStatus.COMPLETE, "finished_at": now, "standing_id": work.id}
    for told in (True, False):
        job = await add_job(services, ann, title=str(told), **ended)
        await put(
            services,
            TriggerDeliveryRow(
                standing_id=work.id, delivery_key=job.id, job_id=job.id, at=now, told=told
            ),
        )
    assert [card.title for card in (await services.desks.read(people["Ann"])).finished] == ["True"]
    for number in range(6):
        await add_job(services, ann, title=str(number), **ended | {"standing_id": None})
    assert len((await services.desks.read(people["Ann"])).finished) == 5


async def test_a_card_leaves_out_files_that_only_a_set_aside_round_had(services, people, model):
    job = await add_job(services, people["Ann"])
    now = services.clock.now()
    kinds = (DeliverableKind.DOCUMENT, DeliverableKind.SLIDES)
    first, second = (
        DeliverableRow(
            job_id=job.id,
            kind=kind,
            title=kind.value,
            filename=kind.value,
            media_type="text/plain",
            created_at=now + timedelta(hours=hours),
        )
        for hours, kind in enumerate(kinds)
    )
    back = RoundRow(
        job_id=job.id,
        number=3,
        by="Ann",
        opened_at=now + timedelta(hours=2),
        model=MODEL,
        from_round=1,
    )
    back.versions_before = {first.id: 1}
    await put(services, first, second, back)
    assert (await services.jobs.card(job.id)).deliverable_kinds == [DeliverableKind.DOCUMENT]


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
    assert [card.unread for card in (await services.desks.read(people["Ann"])).finished] == [True]


async def test_the_mark_never_moves_back_or_ahead_of_now(services, people, model):
    ann = people["Ann"]

    async def unread() -> list[bool]:
        return [card.unread for card in (await services.desks.read(people["Ann"])).finished]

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


@pytest.mark.parametrize(
    ("status", "waiting_for", "is_asked"),
    [
        (JobStatus.WAITING, "approval", True),
        (JobStatus.WAITING, "limit", False),
        (JobStatus.RUNNING, "", False),
        (JobStatus.PAUSED, "", False),
    ],
)
async def test_a_file_to_send_is_asked_about_only_once_it_was_checked(
    services, people, model, status: JobStatus, waiting_for: str, is_asked: bool
) -> None:
    job = await add_job(services, people["Olga"], status=status, waiting_for=waiting_for)
    row = action(services, job)
    row.attachments, row.canonical = ["a"], b'{"payload": {"attachments": []}}'
    await put(services, row)
    asked = [each for each in (await services.desks.read(people["Olga"])).attention if each.action]
    assert bool(asked) is is_asked
