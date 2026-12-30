from datetime import timedelta

import pytest
from sqlalchemy import func, select

from dobby.contract import (
    ActionStatus,
    CommandKind,
    CommandStatus,
    JobStatus,
    MemoryKind,
    MemoryStatus,
    Verb,
)
from dobby.core.errors import Conflict, Forbidden, NotFound
from dobby.jobs.removal import EVIDENCE_GONE
from dobby.store.tables import ActionRow, CommandRow, FileRow, JobRow, MemoryRow
from tests.support.company import add_job, configure
from tests.support.rows import job_file


async def count(services, row: type) -> int:
    async with services.database.session() as session:
        return await session.scalar(select(func.count()).select_from(row)) or 0


async def attach(services, person, job_id: str, name: str) -> str:
    file = await services.files.intake(name, name.encode(), person.id)
    async with services.database.session() as session:
        session.add(job_file(job_id, file.id, file.name, letter=name[0].upper()))
    return file.id


async def act(services, job_id: str, status: ActionStatus) -> str:
    async with services.database.session() as session:
        row = ActionRow(
            job_id=job_id,
            tool="send_email",
            verb=Verb.SHARE,
            title="Send the offer",
            destination="a@example.com",
            canonical=b'{"payload": {}}',
            fingerprint="f",
            status=status,
            proposed_at=services.clock.now(),
        )
        session.add(row)
    return row.id


async def test_a_job_goes_with_its_files_unless_another_job_has_them(services, people, model):
    ann = people["Ann"]
    row, other = await add_job(services, ann), await add_job(services, ann)
    await attach(services, ann, row.id, "own.txt")
    shared = await attach(services, ann, row.id, "shared.txt")
    async with services.database.session() as session:
        session.add(job_file(other.id, shared))
    await services.jobs.delete(row.id, ann)
    async with services.database.session() as session:
        assert list(await session.scalars(select(FileRow.id))) == [shared]
        assert list(await session.scalars(select(JobRow.id))) == [other.id]
    deleted = [e for e in await services.events.read() if e.type == "job.deleted"]
    assert [(e.job_id, e.data) for e in deleted] == [(None, {"job_id": row.id})]


async def test_accepted_lessons_outlive_the_job_without_quoting_it(services, people, model):
    row = await add_job(services, people["Ann"])
    now = services.clock.now()
    async with services.database.session() as session:
        for text, status in (("Guess", MemoryStatus.CANDIDATE), ("Kept", MemoryStatus.ACTIVE)):
            session.add(
                MemoryRow(
                    kind=MemoryKind.METHOD,
                    status=status,
                    text=text,
                    origin="job",
                    job_id=row.id,
                    evidence="The offer said forty euros.",
                    created_at=now,
                    updated_at=now,
                )
            )
    await services.jobs.delete(row.id, people["Ann"])
    async with services.database.session() as session:
        [memory] = await session.scalars(select(MemoryRow))
    assert (memory.text, memory.job_id) == ("Kept", None)
    assert memory.evidence == EVIDENCE_GONE
    assert "forty euros" not in memory.evidence
    [seen] = await services.memories.visible(people["Max"])
    assert seen.evidence == EVIDENCE_GONE  # which gives nothing away


@pytest.mark.parametrize("status", [ActionStatus.EXECUTING, ActionStatus.UNKNOWN])
async def test_the_only_record_of_an_unsettled_action_is_kept(services, people, model, status):
    row = await add_job(services, people["Ann"], status=JobStatus.PARTIAL)
    await act(services, row.id, status)
    with pytest.raises(Conflict, match="Send the offer"):
        await services.jobs.delete(row.id, people["Ann"])


async def test_only_the_requester_and_owners_delete(services, people, model):
    row = await add_job(services, people["Ann"])
    with pytest.raises(NotFound):
        await services.jobs.delete(row.id, people["Max"])
    demoted = people["Ann"].model_copy(update={"role": "viewer"})
    with pytest.raises(Forbidden):
        await services.jobs.delete(row.id, demoted)
    await services.jobs.delete(row.id, people["Olga"])
    assert await count(services, JobRow) == 0


async def test_ended_jobs_are_deleted_when_they_were_kept_long_enough(services, people, model):
    ann, now = people["Ann"], services.clock.now()
    old, recent = now - timedelta(days=40), now - timedelta(days=5)
    ended = {"status": JobStatus.COMPLETE}
    await add_job(services, ann, finished_at=old, **ended)
    kept = [
        await add_job(services, ann, finished_at=recent, **ended),
        await add_job(services, ann, created_at=old),  # still under way
        await add_job(services, ann, finished_at=old, **ended),
    ]
    await act(services, kept[-1].id, ActionStatus.UNKNOWN)
    assert await services.jobs.expire() == 0  # nobody said how long to keep them
    await configure(services, people["Olga"], organisation={"job_retention_days": 30})
    assert await services.jobs.expire() == 1
    async with services.database.session() as session:
        assert set(await session.scalars(select(JobRow.id))) == {row.id for row in kept}


async def test_uploads_that_no_job_used_are_forgotten(services, people, model):
    row = await add_job(services, people["Ann"])
    used = await attach(services, people["Ann"], row.id, "used.txt")
    await services.files.intake("loose.txt", b"loose", people["Ann"].id)
    services.clock.advance(8 * 86400)
    recent = await services.files.intake("recent.txt", b"recent", people["Ann"].id)
    await services.jobs.expire()
    async with services.database.session() as session:
        assert set(await session.scalars(select(FileRow.id))) == {used, recent.id}


async def test_a_job_that_a_worker_holds_is_stopped_before_it_goes(services, people, model):
    """Deleting it under the worker would leave what its open call costs held for ever."""
    ann, now = people["Ann"], services.clock.now()
    held = {"status": JobStatus.RUNNING, "lease_owner": "w1", "lease_until": now + timedelta(60)}
    row = await add_job(services, ann, **held)

    await services.jobs.delete(row.id, ann)
    await services.jobs.delete(row.id, ann)  # asking twice stops it once

    assert await services.jobs.expire() == 0  # it has not ended yet
    async with services.database.session() as session:
        job = await session.get_one(JobRow, row.id)
        commands = list(await session.scalars(select(CommandRow)))
    assert job.delete_when_ended_by == "Ann"
    assert [(c.kind, c.status) for c in commands] == [(CommandKind.CANCEL, CommandStatus.RECEIVED)]

    async with services.database.session() as session:  # the worker stops it
        job = await session.get_one(JobRow, row.id)
        job.status, job.finished_at, job.lease_until = JobStatus.CANCELLED, now, None
    assert await services.jobs.expire() == 1
    assert await count(services, JobRow) == 0
    deleted = [e for e in await services.events.read() if e.type == "job.deleted"]
    assert [e.actor for e in deleted] == ["Ann"]


async def test_a_job_that_nobody_holds_goes_at_once(services, people, model):
    ann = people["Ann"]
    for status in (JobStatus.QUEUED, JobStatus.WAITING, JobStatus.PAUSED):
        row = await add_job(services, ann, status=status)
        await services.jobs.delete(row.id, ann)
    assert await count(services, JobRow) == 0


async def test_a_finished_job_goes_at_once_even_before_its_worker_let_go(services, people, model):
    ann, now = people["Ann"], services.clock.now()
    ended = {"status": JobStatus.COMPLETE, "finished_at": now, "lease_until": now + timedelta(60)}
    row = await add_job(services, ann, **ended)
    await services.jobs.delete(row.id, ann)
    assert await count(services, JobRow) == 0
