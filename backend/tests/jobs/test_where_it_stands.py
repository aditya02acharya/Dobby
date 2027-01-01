"""What a job says of itself while it works: what a stale check was, and what it waits for."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from dobby.contract import CheckStatus, DeliverableKind, JobStatus
from dobby.store.tables import CheckRow, JobRow
from tests.jobs.test_desk import counted
from tests.support.company import add_job

PASSED, FAILED, WAIVED = CheckStatus.PASSED, CheckStatus.FAILED, CheckStatus.WAIVED


async def checked(services, person) -> tuple[JobRow, list[str]]:
    """A job with a file, and the ids of its checks, none of which has run."""
    job = await add_job(services, person)
    made = await services.deliverables.create(job.id, DeliverableKind.DOCUMENT, "Offers")
    await services.deliverables.write(job.id, made.id, b"# Offers\n\nThree came in.")
    return job, [check.id for check in await services.checks.plan(job.id)]


async def ended(services, job: JobRow, check_id: str, *results: CheckStatus) -> None:
    """It ended like this, one after the other, and then the work changed."""
    async with services.database.session() as session:
        for status in results:
            data = {"check_id": check_id, "status": status}
            await services.events.append(session, job.id, "check.finished", data)
        (await session.get_one(CheckRow, check_id)).status = CheckStatus.STALE


async def test_a_stale_check_keeps_what_it_was(services, people, model):
    job, [first, second, third, fourth, *_] = await checked(services, people["Ann"])
    await ended(services, job, first, PASSED)
    await ended(services, job, second, PASSED, FAILED, PASSED, FAILED)
    await ended(services, job, third, FAILED, WAIVED)
    await ended(services, job, fourth)
    checks = {check.id: check for check in (await services.jobs.detail(job.id)).checks}
    assert [checks[each].was for each in (first, second, third, fourth)] == [
        PASSED,
        FAILED,
        WAIVED,
        None,
    ]
    assert {check.status for check in checks.values() if check.was} == {CheckStatus.STALE}


async def test_an_acceptance_that_was_taken_back_does_not_count(services, people, model):
    """The event then says what the row said, and that can be that it was stale."""
    job, [first, second, *_] = await checked(services, people["Ann"])
    await ended(services, job, first, FAILED, WAIVED, CheckStatus.STALE)
    await ended(services, job, second, CheckStatus.STALE)
    checks = {check.id: check.was for check in (await services.jobs.detail(job.id)).checks}
    assert (checks[first], checks[second]) == (FAILED, None)


async def test_it_takes_one_query_for_any_number_of_them(services, people, model):
    job, ids = await checked(services, people["Ann"])
    await ended(services, job, ids[0], PASSED)
    with counted(services) as one:
        await services.jobs.detail(job.id)
    for check_id in ids[1:]:
        await ended(services, job, check_id, PASSED, FAILED)
    with counted(services) as all_of_them:
        await services.jobs.detail(job.id)
    assert len(all_of_them) == len(one)


@pytest.mark.parametrize(
    ("changes", "what"),
    [
        ({"outages": 2, "trouble_with": "model"}, "model"),
        ({"outages": 1, "trouble_with": "sandbox"}, "sandbox"),
        ({"outages": 1, "trouble_with": ""}, ""),
        ({"failures": 1, "trouble_with": "model"}, ""),  # a fault, and the name is an old one
    ],
)
async def test_a_job_that_tries_again_says_when(services, people, model, changes, what):
    job = await add_job(services, people["Ann"])
    since = services.clock.now()
    later = since + timedelta(minutes=4)
    async with services.database.session() as session:
        row = await session.scalar(select(JobRow).where(JobRow.id == job.id))
        row.status, row.trouble_since, row.wake_at = JobStatus.QUEUED, since, later
        for name, value in changes.items():
            setattr(row, name, value)
    away = (await services.jobs.detail(job.id)).away
    assert (away.what, away.since, away.tries_again_at) == (what, since, later)
    assert away.model_dump()["with"] == what, "as the web app reads it"


@pytest.mark.parametrize(
    "changes",
    [
        {"status": JobStatus.QUEUED},  # it waits for its turn
        {"status": JobStatus.RUNNING, "trouble": True},  # it tries now
        {"status": JobStatus.PAUSED, "trouble": True},
    ],
)
async def test_otherwise_nothing_is_away(services, people, model, changes):
    job = await add_job(services, people["Ann"])
    async with services.database.session() as session:
        row = await session.scalar(select(JobRow).where(JobRow.id == job.id))
        row.status = changes["status"]
        if changes.get("trouble"):
            row.trouble_since, row.outages = services.clock.now(), 1
    assert (await services.jobs.detail(job.id)).away is None
