"""When standing work runs. The clock starts on 30 December 2026 at 09:00 UTC."""

import asyncio
from datetime import timedelta

import pytest

from dobby.contract import JobStatus, PersonWrite, Role, StandingWrite
from dobby.core.errors import Conflict, Unavailable
from dobby.jobs.creation import JobCreation
from dobby.store.tables import StandingWorkRow
from tests.standing.conftest import every_day_at_ten, once
from tests.support.company import OTHER_MODEL, configure

HOUR, DAY = 3600, 86400


async def test_it_runs_when_it_is_due_and_once(office):
    work = await office.add(every_day_at_ten())
    assert f"{work.next_run_at:%d %H:%M}" == "30 10:00"
    assert await office.tick(HOUR - 1) == 0
    assert await office.tick(1) == 1
    assert await office.tick() == 0
    [job] = await office.jobs(work.id)
    assert (job.title, job.request, job.requested_by) == ("Fares", "Look up the fares.", "Ann")
    work = await office.read(work.id)
    assert (work.runs, work.last_job_id) == (1, job.id)
    assert f"{work.next_run_at:%d %H:%M}" == "31 10:00"


async def test_after_a_long_sleep_it_catches_up_once(office):
    work = await office.add(every_day_at_ten())
    assert await office.tick(5 * DAY + 3 * HOUR) == 1
    await office.finish(work.id, "Forty euros.")
    assert await office.tick(60) == 0
    work = await office.read(work.id)
    assert (work.runs, f"{work.next_run_at:%m-%d %H:%M}") == (1, "01-05 10:00")


async def test_a_missed_run_is_left_out_when_it_would_be_useless(office):
    work = await office.add(every_day_at_ten(), run_if_missed=False)
    assert await office.tick(5 * HOUR) == 0
    assert f"{(await office.read(work.id)).next_run_at:%d %H:%M}" == "31 10:00"
    assert await office.tick(20 * HOUR + 60) == 1  # a minute late is not missed


async def test_a_run_still_under_way_is_never_joined_by_another(office):
    work = await office.add(every_day_at_ten())
    await office.tick(HOUR)
    assert await office.tick(DAY) == 0
    assert await office.tick(2 * DAY) == 0
    await office.finish(work.id, "Forty euros.")
    assert await office.tick() == 1  # one run for the three it could not start
    await office.finish(work.id, "Forty euros.")
    assert await office.tick() == 0


async def test_several_workers_start_one_run(office):
    work = await office.add(every_day_at_ten())
    office.services.clock.advance(HOUR)
    started = await asyncio.gather(*(office.services.scheduler.run_due() for _ in range(4)))
    assert sum(started) == 1
    assert len(await office.jobs(work.id)) == 1


async def test_work_for_one_moment_ends_after_it(office):
    at = office.services.clock.now() + timedelta(hours=2)
    work = await office.add(once(at))
    assert await office.tick(2 * HOUR) == 1
    work = await office.read(work.id)
    assert (work.active, work.next_run_at) == (False, None)
    assert work.end_reason == "It has run at the chosen time."


async def test_a_moment_missed_for_good_is_explained(office):
    at = office.services.clock.now() + timedelta(hours=2)
    work = await office.add(once(at), run_if_missed=False)
    assert await office.tick(9 * HOUR) == 0
    work = await office.read(work.id)
    assert not work.active
    assert "Dobby was not running" in work.end_reason


async def test_it_ends_after_as_many_runs_as_agreed(office):
    work = await office.add(every_day_at_ten(), max_runs=2)
    for _ in range(4):
        if await office.tick(DAY):
            await office.finish(work.id, "Forty euros.")
    work = await office.read(work.id)
    assert (work.runs, work.active, work.end_reason) == (2, False, "It has run 2 times, as agreed.")


async def test_it_ends_on_its_end_date(office):
    ends_at = office.services.clock.now() + timedelta(days=1)
    work = await office.add(every_day_at_ten(), ends_at=ends_at)
    assert await office.tick(HOUR) == 1
    await office.finish(work.id, "Forty euros.")
    assert await office.tick(DAY) == 0
    work = await office.read(work.id)
    assert (work.active, work.end_reason) == (False, "It has reached its end date.")


async def test_it_stops_when_its_person_may_no_longer_start_jobs(office, people):
    work = await office.add(every_day_at_ten())
    demoted = PersonWrite(name="Ann", role=Role.VIEWER)
    await office.services.people.change(people["Ann"].id, demoted, people["Olga"])
    assert await office.tick(HOUR) == 0
    work = await office.read(work.id)
    assert (work.active, work.end_reason) == (False, "Paused: Ann may no longer start jobs.")
    assert await office.notices() == ["Fares is paused. Ann may no longer start jobs."]


async def test_it_stops_when_its_person_is_gone(office, people):
    work = await office.add(every_day_at_ten(), recipients=[people["Vic"].id])
    await office.services.people.remove(people["Ann"].id, people["Olga"])
    assert await office.tick(HOUR) == 0
    [notice] = await office.notices(people["Vic"])
    assert notice == "Fares is paused. Ann, who set it up, was removed."
    [seen] = await office.services.standing.visible(people["Vic"])
    assert (seen.id, seen.active) == (work.id, False)


async def test_it_stops_when_the_organisation_narrowed_its_limits(office, people):
    work = await office.add(every_day_at_ten(), model=OTHER_MODEL)
    await configure(
        office.services, people["Olga"], organisation={"allowed_models": ["gtw_a/first"]}
    )
    assert await office.tick(HOUR) == 0
    assert "does not permit Second" in (await office.read(work.id)).end_reason


async def test_trouble_that_passes_does_not_stop_it(office, monkeypatch):
    work = await office.add(every_day_at_ten())

    async def unavailable(*_: object) -> None:
        raise Unavailable("The gateway does not answer.")

    with monkeypatch.context() as patch:
        patch.setattr(JobCreation, "vet", unavailable)
        assert await office.tick(HOUR) == 0
    assert (await office.read(work.id)).active
    assert await office.tick(10) == 1


async def test_trouble_with_one_does_not_hold_up_the_others(office, monkeypatch):
    broken = await office.add(every_day_at_ten(), title="Broken")
    work = await office.add(every_day_at_ten())
    vet = JobCreation.vet

    async def sometimes(self, wanted, person):
        if wanted.request == "break":
            raise RuntimeError
        return await vet(self, wanted, person)

    async with office.services.database.session() as session:
        (await session.get_one(StandingWorkRow, broken.id)).request = "break"
    monkeypatch.setattr(JobCreation, "vet", sometimes)
    assert await office.tick(HOUR) == 1
    assert len(await office.jobs(work.id)) == 1


async def test_running_it_now_leaves_the_schedule_alone(office):
    work = await office.add(every_day_at_ten())
    ran = await office.services.standing.run_now(work.id, office.ann)
    assert (ran.runs, ran.next_run_at) == (1, work.next_run_at)
    with pytest.raises(Conflict, match="still under way"):
        await office.services.standing.run_now(work.id, office.ann)
    assert await office.tick(HOUR) == 0
    await office.finish(work.id, "Forty euros.")
    assert await office.tick() == 1


async def test_paused_work_runs_only_by_hand(office):
    work = await office.add(every_day_at_ten(), active=False)
    assert work.next_run_at is None
    assert await office.tick(DAY) == 0
    ran = await office.services.standing.run_now(work.id, office.ann)
    assert (ran.runs, ran.active) == (1, False)


async def test_it_pauses_after_three_runs_without_a_usable_result(office):
    work = await office.add(every_day_at_ten())
    for _ in range(3):
        assert await office.tick(DAY) == 1
        await office.finish(
            work.id, status=JobStatus.BLOCKED, headline="The site asks for a password."
        )
    assert await office.tick(DAY) == 0
    work = await office.read(work.id)
    assert not work.active
    assert "The last 3 runs" in work.end_reason
    assert "asks for a password" in work.end_reason
    assert sum("is paused" in notice for notice in await office.notices()) == 1


async def test_cancelled_runs_are_no_failures(office):
    work = await office.add(every_day_at_ten())
    for _ in range(4):
        assert await office.tick(DAY) == 1
        await office.finish(work.id, status=JobStatus.CANCELLED, headline="Cancelled.")
    await office.tick()
    assert (await office.read(work.id)).active
    assert await office.notices() == []


async def test_owners_hear_that_it_stopped_when_its_person_is_gone(office, people):
    await office.add(every_day_at_ten())
    await office.services.people.remove(office.ann.id, people["Olga"])
    await office.tick(DAY)
    [notice] = await office.notices(people["Olga"])
    assert "Fares is paused" in notice


async def test_an_end_date_that_was_moved_at_the_last_moment_counts(office):
    clock = office.services.clock
    work = await office.add(every_day_at_ten(), ends_at=clock.now() + timedelta(hours=2))
    clock.advance(3 * HOUR)
    late = clock.now()
    write = StandingWrite(
        title="Fares",
        request="Look.",
        trigger=every_day_at_ten(),
        ends_at=late + timedelta(days=9),
    )
    await office.services.standing.change(work.id, write, office.ann)
    await office.services.scheduler._end(work.id, late)  # found just before the change
    assert (await office.read(work.id)).active
