"""Removing a person: their unfinished work stops, or goes to somebody who takes it over."""

import pytest
from sqlalchemy import select

from dobby.contract import (
    CommandKind,
    JobStatus,
    KeptWrite,
    NotifyWhen,
    PersonWrite,
    Role,
    StandingWrite,
    Trigger,
    TriggerKind,
)
from dobby.core.errors import Conflict, Invalid
from dobby.store.tables import CommandRow, DecisionRow, JobGrantRow, StandingWorkRow
from tests.support.company import add_job, read_job


async def _standing(services, person, recipients=()) -> str:
    write = StandingWrite(
        title="Prices every morning",
        request="Look up the prices.",
        trigger=Trigger(kind=TriggerKind.CRON, cron="0 7 * * *"),
        notify=NotifyWhen.ALWAYS,
        recipients=list(recipients),
    )
    return (await services.standing.add(write, person)).id


async def test_the_unfinished_work_of_a_removed_person_stops(services, people, model):
    ann, olga = people["Ann"], people["Olga"]
    running = await add_job(services, ann, status=JobStatus.WAITING)
    done = await add_job(services, ann, status=JobStatus.COMPLETE, finished_at=services.clock.now())
    other = await add_job(services, people["Max"], status=JobStatus.WAITING)
    standing_id = await _standing(services, ann)

    await services.people.remove(ann.id, olga)

    async with services.database.session() as session:
        commands = list(await session.scalars(select(CommandRow)))
        standing = await session.get_one(StandingWorkRow, standing_id)
    assert [(c.job_id, c.kind, c.by) for c in commands] == [
        (running.id, CommandKind.CANCEL, "Owner")
    ]
    stopped = await read_job(services, running.id)
    assert (stopped.status, stopped.requested_by, stopped.requested_by_id) == (
        JobStatus.QUEUED,  # for the worker, which ends it as cancelled
        "Ann",
        None,
    )
    assert (await read_job(services, done.id)).status == JobStatus.COMPLETE
    assert (await read_job(services, other.id)).status == JobStatus.WAITING
    assert (standing.active, standing.next_run_at) == (False, None)
    assert standing.end_reason == "Paused: Ann, who set it up, was removed."
    [waiting] = (await services.desks.read(olga)).attention
    assert (waiting.kind, waiting.id) == ("standing", standing_id)


async def test_a_new_name_does_not_make_a_stranger_of_anybody(services, people, model):
    """The web app offers what somebody may do in a job by the name of whoever asked for it."""
    ann = people["Ann"]
    own = await add_job(services, ann)
    other = await add_job(services, people["Max"])
    kept = await services.kept.keep(KeptWrite(text="Write in British English."), ann)

    renamed = await services.people.change(
        ann.id, PersonWrite(name="Anna", role=ann.role), people["Olga"]
    )

    assert (await services.jobs.detail(own.id, renamed)).requested_by == "Anna"
    assert (await services.jobs.detail(other.id, people["Max"])).requested_by == "Max"
    [mine] = await services.kept.visible(renamed)
    assert (mine.id, mine.by) == (kept.id, "Anna")


async def test_somebody_else_takes_the_work_over(services, people, model):
    ann, max_, olga = people["Ann"], people["Max"], people["Olga"]
    running = await add_job(services, ann, status=JobStatus.WAITING, idempotency_key="k1")
    done = await add_job(services, ann, status=JobStatus.COMPLETE, finished_at=services.clock.now())
    await services.jobs.share(running.id, [max_.id], [], ann)
    standing_id = await _standing(services, ann)

    await services.people.remove(ann.id, olga, successor_id=max_.id)

    async with services.database.session() as session:
        commands = list(await session.scalars(select(CommandRow)))
        grants = list(await session.scalars(select(JobGrantRow)))
        standing = await session.get_one(StandingWorkRow, standing_id)
        decisions = list(await session.scalars(select(DecisionRow)))
    assert commands == []
    assert grants == []
    moved = await read_job(services, running.id)
    assert (moved.status, moved.requested_by, moved.requested_by_id, moved.idempotency_key) == (
        JobStatus.WAITING,
        "Max",
        max_.id,
        None,
    )
    assert (await read_job(services, done.id)).requested_by == "Ann"  # history keeps the name
    assert (standing.active, standing.created_by_id) == (True, max_.id)
    assert [(d.job_id, d.text, d.by) for d in decisions] == [
        (running.id, "Max took this job over from Ann.", "Owner")
    ]


async def test_who_cannot_take_work_over(services, people, model):
    ann, vic, olga = people["Ann"], people["Vic"], people["Olga"]
    job = await add_job(services, ann, status=JobStatus.WAITING)
    with pytest.raises(Invalid, match="can only read"):
        await services.people.remove(ann.id, olga, successor_id=vic.id)
    with pytest.raises(Invalid, match="their own work"):
        await services.people.remove(ann.id, olga, successor_id=ann.id)
    assert (await read_job(services, job.id)).requested_by_id == ann.id


async def test_a_removal_that_is_refused_stops_nothing(services, people, model):
    olga = people["Olga"]
    job = await add_job(services, olga, status=JobStatus.WAITING)
    with pytest.raises(Conflict, match="Someone has to be the owner"):
        await services.people.remove(olga.id, olga)
    async with services.database.session() as session:
        assert list(await session.scalars(select(CommandRow))) == []
    assert (await read_job(services, job.id)).status == JobStatus.WAITING


async def test_whoever_starts_orphaned_standing_work_again_answers_for_it(services, people, model):
    ann, olga = people["Ann"], people["Olga"]
    standing_id = await _standing(services, ann)
    await services.people.remove(ann.id, olga)
    write = StandingWrite(
        title="Prices every morning",
        request="Look up the prices.",
        trigger=Trigger(kind=TriggerKind.CRON, cron="0 7 * * *"),
    )
    assert (await services.standing.change(standing_id, write, olga)).active
    services.clock.advance(24 * 3600)
    assert await services.scheduler.run_due() == 1
    [job] = await services.jobs.find(olga, standing_id=standing_id)
    assert job.requested_by == "Owner"


async def test_the_one_who_leaves_is_no_recipient_any_more(services, people, model):
    """Standing work that only told the person who set it up."""
    ann, max_, olga = people["Ann"], people["Max"], people["Olga"]
    paused = await _standing(services, ann, recipients=[ann.id])
    await services.people.remove(ann.id, olga)
    async with services.database.session() as session:
        row = await session.get_one(StandingWorkRow, paused)
    assert row.recipients == []

    taken_over = await _standing(services, max_, recipients=[max_.id, olga.id])
    await services.people.remove(max_.id, olga, successor_id=olga.id)
    async with services.database.session() as session:
        assert (await session.get_one(StandingWorkRow, taken_over)).recipients == [olga.id]


async def test_the_work_of_somebody_who_may_only_read_now_stops(services, people, model):
    ann, olga = people["Ann"], people["Olga"]
    running = await add_job(services, ann, status=JobStatus.WAITING)
    done = await add_job(services, ann, status=JobStatus.COMPLETE, finished_at=services.clock.now())
    standing_id = await _standing(services, ann)

    await services.people.change(ann.id, PersonWrite(name="Ann B", role=Role.MEMBER), olga)
    assert (await read_job(services, running.id)).status == JobStatus.WAITING

    await services.people.change(ann.id, PersonWrite(name="Ann B", role=Role.VIEWER), olga)
    async with services.database.session() as session:
        commands = list(await session.scalars(select(CommandRow)))
        standing = await session.get_one(StandingWorkRow, standing_id)
    assert [(c.job_id, c.kind) for c in commands] == [(running.id, CommandKind.CANCEL)]
    assert (await read_job(services, done.id)).status == JobStatus.COMPLETE
    assert (standing.active, standing.created_by_id) == (False, ann.id)
    assert standing.end_reason == "Paused: Ann B may no longer start jobs."
