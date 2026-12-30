from datetime import timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select

from dobby.contract import Limits, StandingWrite
from dobby.core.errors import Forbidden, Invalid, NotFound
from dobby.store.tables import JobRow
from tests.standing.conftest import every_day_at_ten, once
from tests.support.company import configure

DAY = 86400


def write(**changes) -> StandingWrite:
    values: dict[str, Any] = {"title": "Fares", "request": "Look.", "trigger": every_day_at_ten()}
    return StandingWrite(**values | changes)


async def test_impossible_work_is_refused_when_it_is_set_up(office, people):
    now = office.services.clock.now()
    await configure(office.services, people["Olga"], organisation={"max_job_usd": Decimal(5)})
    for changes, problem in [
        ({"limits": Limits(budget_usd=Decimal(9))}, "at most"),
        ({"limits": Limits(deadline_at=now + timedelta(days=2))}, "only suit the first run"),
        ({"recipients": ["gone"]}, "no longer here"),
        ({"model": "gtw_a/none"}, "not offered"),
        ({"ends_at": now}, "already passed"),
        ({"title": "  "}, "title"),
        ({"trigger": once(now)}, "already passed"),
    ]:
        with pytest.raises(Invalid, match=problem):
            await office.services.standing.add(write(**changes), office.ann)


async def test_a_change_of_words_keeps_the_next_run(office):
    work = await office.add(every_day_at_ten())
    changed = await office.services.standing.change(work.id, write(title="Prices"), office.ann)
    assert (changed.title, changed.next_run_at) == ("Prices", work.next_run_at)


async def test_resuming_counts_from_now(office):
    work = await office.add(every_day_at_ten())
    paused = await office.services.standing.change(work.id, write(active=False), office.ann)
    assert (paused.next_run_at, paused.end_reason) == (None, "Paused by a person.")
    assert await office.tick(5 * DAY) == 0
    resumed = await office.services.standing.change(work.id, write(), office.ann)
    assert (resumed.end_reason, f"{resumed.next_run_at:%m-%d}") == ("", "01-04")
    assert await office.tick() == 0  # what passed while it was paused was not missed


async def test_work_that_ran_as_often_as_agreed_needs_more_to_go_on(office):
    work = await office.add(every_day_at_ten(), max_runs=1)
    await office.tick(DAY)
    await office.finish(work.id)
    with pytest.raises(Invalid, match="1 of 1 agreed runs"):
        await office.services.standing.change(work.id, write(max_runs=1), office.ann)
    resumed = await office.services.standing.change(work.id, write(max_runs=3), office.ann)
    assert resumed.active


async def test_who_may_see_and_change_it(office, people):
    work = await office.add(every_day_at_ten(), recipients=[people["Max"].id])
    assert [w.id for w in await office.services.standing.visible(people["Max"])] == [work.id]
    assert await office.services.standing.visible(people["Pat"]) == []
    with pytest.raises(NotFound):
        await office.services.standing.change(work.id, write(), people["Pat"])
    with pytest.raises(Forbidden):
        await office.services.standing.run_now(work.id, people["Max"])
    await office.services.standing.remove(work.id, people["Olga"])
    assert await office.services.standing.visible(office.ann) == []


async def test_its_jobs_outlive_it(office):
    work = await office.add(every_day_at_ten())
    await office.tick(DAY)
    [job] = await office.jobs(work.id)
    await office.services.standing.remove(work.id, office.ann)
    async with office.services.database.session() as session:
        assert await session.scalar(select(JobRow.standing_id).where(JobRow.id == job.id)) is None


async def test_it_can_be_paused_when_it_would_no_longer_be_permitted(office, people):
    work = await office.add(every_day_at_ten(), limits=Limits(budget_usd=Decimal(9)))
    await configure(office.services, people["Olga"], organisation={"max_job_usd": Decimal(5)})
    limits = Limits(budget_usd=Decimal(9))
    paused = write(limits=limits, active=False)
    assert not (await office.services.standing.change(work.id, paused, office.ann)).active
    with pytest.raises(Invalid, match="at most"):
        await office.services.standing.change(work.id, write(limits=limits), office.ann)


async def test_a_recipient_who_has_gone_does_not_prevent_changes(office, people):
    vic = people["Vic"].id
    work = await office.add(every_day_at_ten(), recipients=[vic])
    await office.services.people.remove(vic, people["Olga"])
    changed = write(title="Prices", recipients=[vic])
    assert (await office.services.standing.change(work.id, changed, office.ann)).title == "Prices"


async def test_amounts_no_schedule_can_hold_are_refused(office, client):
    trigger = {"kind": "page_change", "url": "https://example.com", "every_minutes": 10**15}
    for changes in ({"trigger": trigger}, {"max_runs": 3 * 10**9}):
        body = {"title": "Fares", "request": "Look.", "trigger": {"kind": "webhook"}} | changes
        assert (await client.post("/standing", json=body)).status_code == 422
