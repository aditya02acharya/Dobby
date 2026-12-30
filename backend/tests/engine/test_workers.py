"""Several workers, each with several jobs."""

import asyncio
from datetime import timedelta

import pytest

from dobby.contract import CommandKind, JobStatus, Role
from dobby.engine.lease import LeaseLost, Leases
from dobby.store.tables import JobRow, PersonRow

from .harness import Engine
from .script import Script, use, writes
from .test_whole_jobs import GOOD, writes_then_submits


async def allow(engine: Engine, parallel: int) -> None:
    settings = await engine.services.preferences.get()
    settings.max_parallel_jobs = parallel
    await engine.services.preferences.put(settings, engine.owner.name)


@pytest.fixture
def leases(engine: Engine):
    def of(owner: str) -> Leases:
        return Leases(engine.services.database, engine.clock, owner, seconds=45)

    return of


async def test_two_workers_share_the_work(engine: Engine, script: Script) -> None:
    script.work = writes_then_submits()
    engine.start()
    engine.start()
    jobs = [await engine.add_job(f"Question {number}") for number in range(6)]
    for job_id in jobs:
        assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
        assert (await engine.job(job_id)).epoch == 1, "nobody took a job from anybody"
        assert len(await engine.events(job_id, "deliverable.version")) == 1


async def test_places_are_limited_across_workers(engine: Engine, leases) -> None:
    for number in range(4):
        await engine.add_job(f"Question {number}")
    one, two = leases("one"), leases("two")
    claimed = await asyncio.gather(*[each.claim(3) for each in (one, two, one, two, one)])
    assert len([lease for lease in claimed if lease]) == 3
    assert len({lease.job_id for lease in claimed if lease}) == 3


async def test_a_full_house_still_stops_jobs(engine: Engine, leases) -> None:
    busy = await engine.add_job("Busy")
    held = await leases("one").claim(1)
    assert held
    assert held.job_id == busy
    waiting = await engine.add_job("Waiting")
    assert await leases("two").claim(1) is None
    await engine.tell(waiting, CommandKind.CANCEL)
    stopping = await leases("two").claim(1)
    assert stopping
    assert stopping.job_id == waiting


async def test_everyone_gets_a_turn(engine: Engine, leases) -> None:
    """One person's many jobs do not keep another person's only job waiting."""
    async with engine.services.database.session() as session:
        for name in ("ann", "bob"):
            row = PersonRow(id=name, name=name, role=Role.MEMBER, created_at=engine.clock.now())
            session.add(row)
    ann = [await engine.add_job(f"Ann {number}", requested_by_id="ann") for number in range(3)]
    engine.clock.advance(60)
    bob = await engine.add_job("Bob", requested_by_id="bob")
    order = [(await leases(f"worker {number}").claim(10)).job_id for number in range(4)]
    assert order == [ann[0], bob, ann[1], ann[2]]


async def test_a_lost_lease_writes_nothing(engine: Engine, leases) -> None:
    job_id = await engine.add_job()
    old, new = leases("old"), leases("new")
    first = await old.claim(1)
    engine.clock.advance(46)
    second = await new.claim(1)
    assert second.epoch == first.epoch + 1
    assert not await old.renew(first)
    with pytest.raises(LeaseLost):
        async with old.write(first) as (_, job):
            job.activity = "I am still here"
    await old.release(first)
    async with new.write(second) as (_, job):
        assert (job.id, job.activity, job.lease_owner) == (job_id, "", "new")


async def test_a_job_waits_for_its_time(engine: Engine, leases) -> None:
    await engine.add_job(wake_at=engine.clock.now() + timedelta(minutes=5))
    assert await leases("one").claim(1) is None
    engine.clock.advance(301)
    assert await leases("one").claim(1)


async def test_time_after_a_crash_is_not_working_time(engine: Engine, leases) -> None:
    job_id = await engine.add_job()
    lease = await leases("one").claim(1)
    async with leases("one").write(lease) as (_, job):
        job.clock, job.clock_since = "working", engine.clock.now()
    engine.clock.advance(3_600)
    assert await leases("two").claim(1)
    job = await engine.job(job_id)
    assert job.working_seconds == 45, "at most until the lease ended"
    assert job.clock == "waiting"


async def test_a_worker_that_stops_hands_its_jobs_on(engine: Engine, script: Script) -> None:
    script.work = lambda request: writes(request, GOOD).delivered(seconds=15)
    engine.start(grace=0.2)
    job_id = await engine.add_job()

    async def asked() -> bool:
        return bool(script.work_requests)

    await engine.until(asked)
    await engine.stop()
    job = await engine.job(job_id)
    assert (job.lease_owner, job.status, job.clock) == (None, JobStatus.RUNNING, "waiting")
    assert (await engine.services.budget.summary(job_id)).reserved_usd == 0
    script.work = writes_then_submits()
    engine.start()
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE


async def test_a_step_that_ends_in_time_is_kept(engine: Engine, script: Script) -> None:
    script.work = lambda request: use(
        request, "take_note", text=f"Note {len(script.work_requests)}"
    ).delivered(seconds=0.5)
    engine.start(grace=10)
    job_id = await engine.add_job()

    async def asked() -> bool:
        return bool(script.work_requests)

    await engine.until(asked)
    await engine.stop()
    finished = await engine.events(job_id, "step.finished")
    assert len(finished) == len(script.work_requests)


async def test_a_worker_that_lost_its_job_stops_working_on_it(
    engine: Engine, script: Script
) -> None:
    """The person pauses, with nobody holding a lease as far as the server can tell."""
    script.work = lambda request: writes(request, GOOD).delivered(seconds=15)
    engine.start(lease_seconds=1.0)
    job_id = await engine.add_job()

    async def asked() -> bool:
        return bool(script.work_requests)

    await engine.until(asked)
    async with engine.services.database.session() as session:
        job = await session.get_one(JobRow, job_id)
        job.epoch += 1
        job.lease_owner, job.lease_until = "somebody", engine.clock.now() + timedelta(days=1)
    supervisor = engine.supervisors[0][0]

    async def given_up() -> bool:
        return not supervisor.running

    await engine.until(given_up)
    job = await engine.job(job_id)
    assert job.lease_owner == "somebody"
    assert not await engine.events(job_id, "deliverable.version")
