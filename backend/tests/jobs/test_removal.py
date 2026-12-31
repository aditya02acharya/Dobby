import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import func, select, text

from dobby.contract import (
    ActionStatus,
    CommandKind,
    CommandStatus,
    JobStatus,
    KeptAbout,
    Verb,
)
from dobby.core.errors import Conflict, Forbidden, NotFound
from dobby.sources.materials import require_own
from dobby.store.tables import (
    ActionRow,
    CommandRow,
    FileRow,
    JobRow,
    KeptRow,
    StandingWorkRow,
    SuggestionRow,
    TriggerDeliveryRow,
)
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


async def test_what_is_kept_outlives_the_job_without_quoting_it(services, people, model):
    ann = people["Ann"]
    now = services.clock.now()
    said = "The offer said forty euros."
    rows = [await add_job(services, ann) for _ in range(2)]
    async with services.database.session() as session:
        session.add(
            KeptRow(
                person_id=ann.id, by="Ann", text="Kept", about=KeptAbout.METHOD, evidence=said,
                job_id=rows[0].id, created_at=now, updated_at=now,
            )
        )  # fmt: skip
        session.add_all(
            SuggestionRow(
                person_id=ann.id, job_id=row.id, text=text, about=KeptAbout.METHOD, words=said,
                made_by="learn@1", refused=refused, at=now,
            )
            for row, text, refused in zip(rows, ("Open", "Refused"), (False, True), strict=True)
        )  # fmt: skip
    for row in rows:
        await services.jobs.delete(row.id, ann)
    async with services.database.session() as session:
        [kept] = await session.scalars(select(KeptRow))
        [refused] = await session.scalars(select(SuggestionRow))
    assert (kept.text, kept.job_id, kept.evidence) == ("Kept", None, "")
    assert (refused.text, refused.job_id, refused.words) == ("Refused", None, "")


async def test_the_runs_of_standing_work_keep_none_of_the_words_of_a_deleted_job(
    services, people, model
):
    ann, now = people["Ann"], services.clock.now()
    first, last = await add_job(services, ann), await add_job(services, ann)
    async with services.database.session() as session:
        work = StandingWorkRow(
            title="Fares", request="x", trigger={}, limits={}, last_change="Zone 5 costs more.",
            created_at=now,
        )  # fmt: skip
        session.add(work)
        for day, (job, zone) in enumerate(((first, 4), (last, 5))):
            at = now + timedelta(days=day)
            session.add(
                TriggerDeliveryRow(
                    standing_id=work.id, delivery_key=job.id, payload={"text": f"Zone {zone}"},
                    job_id=job.id, at=at, reported_at=at, news=f"Zone {zone} costs more.",
                )
            )  # fmt: skip

    async def left() -> tuple[str, list[tuple[object, object]]]:
        async with services.database.session() as session:
            runs = select(TriggerDeliveryRow).order_by(TriggerDeliveryRow.at)
            said = [(each.payload, each.news) for each in await session.scalars(runs)]
            return (await session.get_one(StandingWorkRow, work.id)).last_change, said

    await services.jobs.delete(first.id, ann)
    of_last = ({"text": "Zone 5"}, "Zone 5 costs more.")
    assert await left() == ("Zone 5 costs more.", [({}, None), of_last])
    await services.jobs.delete(last.id, ann)
    assert await left() == ("", [({}, None), ({}, None)])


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
    services.clock.advance(31 * 86400)
    recent = await services.files.intake("recent.txt", b"recent", people["Ann"].id)
    await services.jobs.expire()
    async with services.database.session() as session:
        assert set(await session.scalars(select(FileRow.id))) == {used, recent.id}


async def test_any_number_of_loose_uploads_is_forgotten(services, people, model):
    """One statement takes at most 65,535 values."""
    file = await services.files.intake("loose.txt", b"loose", people["Ann"].id)
    names = "name, media_type, size_bytes, outline, title, author, version, private, readable"
    names += ", note, receipt, origin, untrusted, sha256, uploaded_at"
    copies = f"INSERT INTO files (id, {names}) SELECT id || n, {names} FROM files, "
    async with services.database.session() as session:
        await session.execute(text(copies + "generate_series(1, 66000) AS n"))
    services.clock.advance(31 * 86400)
    for _ in range(7):
        await services.jobs.expire()
    async with services.database.session() as session:
        assert await session.get(FileRow, file.id) is None
        assert await session.scalar(select(func.count()).select_from(FileRow)) == 0


async def test_an_upload_that_a_job_just_takes_is_not_forgotten_under_it(services, people, model):
    """The job that names it holds it, and has it once it is there."""
    ann = people["Ann"]
    file = await services.files.intake("old.txt", b"old", ann.id)
    services.clock.advance(31 * 86400)
    async with services.database.session() as session:
        await require_own(session, ann, [file.id])
        await asyncio.wait_for(services.jobs.expire(), 5)
    async with services.database.session() as session:
        assert list(await session.scalars(select(FileRow.id))) == [file.id]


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
