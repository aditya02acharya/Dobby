from datetime import timedelta
from decimal import Decimal

from dobby.contract import (
    CommandKind,
    CommandStatus,
    CommandTiming,
    CostBasis,
    JobStatus,
    SpendPurpose,
    StrandRole,
)
from dobby.store.job_state import move
from dobby.store.tables import CommandRow, JobRow, OutcomeRow, SpendEntryRow, StrandRow
from tests.jobs.test_desk import busy_job, counted
from tests.support.company import add_job


async def go(services, job_id: str, status: JobStatus, waiting_for: str = "") -> None:
    async with services.database.session() as session:
        row = await session.get_one(JobRow, job_id)
        now = services.clock.now()
        await move(session, services.events, row, status, at=now, waiting_for=waiting_for)


async def test_working_and_waiting_are_counted_apart(services, people, model):
    job = await add_job(services, people["Ann"], limits={"working_minutes": 30})
    services.clock.advance(60)
    await go(services, job.id, JobStatus.RUNNING)
    services.clock.advance(300)
    await go(services, job.id, JobStatus.WAITING, "question")
    services.clock.advance(3600)
    await go(services, job.id, JobStatus.RUNNING)
    services.clock.advance(120)
    detail = await services.jobs.detail(job.id)
    assert (detail.time.working_seconds, detail.time.waiting_seconds) == (420, 3660)
    assert detail.time.working_limit_seconds == 1800
    await go(services, job.id, JobStatus.PAUSED)
    services.clock.advance(7200)
    paused = await services.jobs.detail(job.id)
    assert paused.time == detail.time.model_copy()  # a paused job uses no time at all


async def test_a_job_under_way_says_what_stopping_now_would_leave(services, people, model):
    job = await busy_job(services, people["Ann"])
    detail = await services.jobs.detail(job.id)
    assert detail.if_stopped_now is not None
    assert detail.if_stopped_now.status != JobStatus.COMPLETE
    assert detail.if_stopped_now.gaps
    assert detail.outcome is None
    async with services.database.session() as session:
        assert (await session.get_one(JobRow, job.id)).status == JobStatus.RUNNING


async def test_an_ended_job_shows_the_outcome_of_its_last_round(services, people, model):
    job = await add_job(services, people["Ann"], round=2, status=JobStatus.COMPLETE)
    now = services.clock.now()
    async with services.database.session() as session:
        for round_, headline in ((1, "First try."), (2, "Now complete.")):
            session.add(
                OutcomeRow(
                    job_id=job.id,
                    round=round_,
                    status=JobStatus.COMPLETE,
                    headline=headline,
                    decided_at=now + timedelta(minutes=round_),
                )
            )
    detail = await services.jobs.detail(job.id)
    assert (detail.outcome.headline, detail.if_stopped_now) == ("Now complete.", None)
    assert (await services.jobs.card(job.id)).round == 2, "which the desk says"


async def test_assistants_show_what_they_have_cost(services, people, model):
    job = await add_job(services, people["Ann"])
    now = services.clock.now()
    async with services.database.session() as session:
        strand = StrandRow(
            job_id=job.id,
            role=StrandRole.ASSISTANT,
            title="Prices",
            assignment="Find the prices.",
            model=model,
            created_at=now,
        )
        session.add(strand)
        await session.flush()
        session.add_all(
            SpendEntryRow(
                job_id=job.id,
                strand_id=strand.id,
                day=now.date(),
                purpose=SpendPurpose.WORK,
                model=model,
                reserved_usd=Decimal(1),
                actual_usd=Decimal("0.02"),
                basis=CostBasis.REPORTED,
                settled=True,
                at=now,
            )
            for _ in range(3)
        )
    [shown] = (await services.jobs.detail(job.id)).strands
    assert shown.spent_usd == Decimal("0.06")


async def test_the_steps_of_the_lead_are_those_of_the_job(services, people):
    job = await add_job(services, people["Ann"])
    async with services.database.session() as session:
        (await session.get_one(JobRow, job.id)).step = 7
        for role, title, steps in (
            (StrandRole.LEAD, "The job", 0),  # counted on the job itself
            (StrandRole.ASSISTANT, "Prices", 2),
        ):
            strand = StrandRow(
                job_id=job.id,
                role=role,
                title=title,
                model="m",
                steps=steps,
                created_at=services.clock.now(),
            )
            session.add(strand)
    strands = (await services.jobs.detail(job.id)).strands
    assert {strand.title: strand.steps for strand in strands} == {"The job": 7, "Prices": 2}


async def test_reading_a_job_takes_the_same_queries_however_much_it_holds(services, people, model):
    ann = people["Ann"]
    empty, busy = await add_job(services, ann), await busy_job(services, ann)
    with counted(services) as few:
        await services.jobs.detail(empty.id)
    with counted(services) as more:
        await services.jobs.detail(busy.id)
    assert len(more) - len(few) <= 6


async def test_how_much_of_the_model_people_have_filled(services, people, model):
    job = await add_job(services, people["Ann"], request="Which depot comes first?")
    await go(services, job.id, JobStatus.RUNNING)
    now = services.clock.now()
    lead = StrandRow(job_id=job.id, role=StrandRole.LEAD, title="", model=job.model, created_at=now)
    async with services.database.session() as session:
        session.add(lead)
    little = (await services.jobs.detail(job.id)).said_share
    assert 0 < little < 0.01
    for number in range(1, 4):
        said = CommandRow(
            job_id=job.id,
            number=number,
            kind=CommandKind.STEER,
            timing=CommandTiming.NOW,
            text=f"Instruction {number}: " + "name the depot and its street in full. " * 300,
            status=CommandStatus.APPLIED,
            by="Ann",
            at=now,
            applied_at=now,
        )
        async with services.database.session() as session:
            session.add(said)
    much = (await services.jobs.detail(job.id)).said_share
    assert little + 0.05 < much < 1
