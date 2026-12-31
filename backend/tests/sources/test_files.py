"""Uploaded files: read once, and gone with the last job that uses them."""

import asyncio

import pytest
from sqlalchemy import select, text

from dobby.contract import PersonWrite, Role
from dobby.store.tables import FileRow, JobFileRow, JobRow
from tests.support import documents
from tests.support.rows import job_file, job_row
from tests.support.sign_in import use_session


async def job_with(services, *file_ids: str) -> str:
    async with services.database.session() as session:
        job = job_row()
        session.add(job)
        session.add_all(
            job_file(job.id, file_id, letter=letter)
            for file_id, letter in zip(file_ids, "ABCDEFGH", strict=False)
        )
    return job.id


async def files_left(services) -> set[str]:
    async with services.database.session() as session:
        return set(await session.scalars(select(FileRow.id)))


async def test_an_upload_is_read_at_once(client, services):
    sent = {"file": ("offer.docx", documents.word())}
    readable = (await client.post("/files", files=sent)).json()
    assert (readable["readable"], readable["note"]) == (True, "")
    async with services.database.session() as session:
        row = await session.get_one(FileRow, readable["id"])
    assert (row.title, row.author, row.version) == (
        "Offer",
        "Mira Sand",
        "Last saved 5 November 2026",
    )
    assert "The price is 90 euros" in await services.blobs.get_text(row.text_sha256)
    assert [part["label"] for part in row.outline] == ["Offer", "Price"]

    scan = {"file": ("scan.pdf", documents.scanned("", ""))}
    unreadable = await client.post("/files", files=scan)
    assert unreadable.status_code == 201
    assert unreadable.json()["readable"] is False
    assert unreadable.json()["note"] == "Both pages are scans, so their words cannot be quoted."


async def test_a_file_nobody_uses_can_be_deleted(client, services):
    file = await services.files.intake("a.txt", b"hello")
    assert (await client.delete(f"/files/{file.id}")).status_code == 204
    assert (await client.get(f"/files/{file.id}")).status_code == 404
    assert (await client.delete(f"/files/{file.id}")).status_code == 404


async def test_a_file_that_a_job_uses_stays(client, services):
    file = await services.files.intake("a.txt", b"hello")
    await job_with(services, file.id)
    refused = await client.delete(f"/files/{file.id}")
    assert refused.status_code == 409
    assert "last job that uses it" in refused.json()["error"]["message"]
    assert await files_left(services) == {file.id}


async def test_only_the_uploader_or_an_owner_deletes(client, services):
    [owner] = await services.people.everyone()
    await services.people.change(owner.id, _person("Owner", Role.OWNER), owner)
    ann = await services.people.add(_person("Ann", Role.MEMBER), owner)
    ben = await services.people.add(_person("Ben", Role.MEMBER), owner)
    file = await services.files.intake("a.txt", b"hello", ann.id)
    use_session(client, await services.sessions.start(ben.id))
    assert (await client.delete(f"/files/{file.id}")).status_code == 404  # he cannot see it
    use_session(client, await services.sessions.start(ann.id))
    assert (await client.delete(f"/files/{file.id}")).status_code == 204


async def test_a_job_takes_only_its_own_files_with_it(services):
    shared, own, unused = [
        (await services.files.intake(f"{name}.txt", name.encode())).id
        for name in ("shared", "own", "unused")
    ]
    first = await job_with(services, shared, own)
    second = await job_with(services, shared)

    async def remove(job_id: str) -> int:
        async with services.database.session() as session:
            count = await services.files.release(session, job_id)
            await session.delete(await session.get_one(JobRow, job_id))
        return count

    assert await remove(first) == 1
    assert await files_left(services) == {shared, unused}
    assert await remove(second) == 1
    assert await files_left(services) == {unused}


@pytest.mark.parametrize("data", [b"", b" "])
async def test_an_empty_file(client, data):
    answer = await client.post("/files", files={"file": ("a.txt", data)})
    assert answer.status_code == (201 if data else 422)


def _person(name: str, role: Role) -> PersonWrite:
    return PersonWrite(name=name, role=role, passcode="correct horse")


async def test_two_last_jobs_that_go_at_once_leave_nothing(services):
    file = (await services.files.intake("shared.txt", b"shared")).id
    jobs = [await job_with(services, file) for _ in range(2)]
    both_started = asyncio.Barrier(2)

    async def remove(job_id: str) -> None:
        async with services.database.session() as session:
            await session.scalar(select(1))
            await both_started.wait()
            await services.files.release(session, job_id)
            await asyncio.sleep(0.2)
            await session.delete(await session.get_one(JobRow, job_id))

    await asyncio.gather(*map(remove, jobs))
    assert await files_left(services) == set()


async def test_a_job_that_is_given_a_file_just_then_keeps_it(services):
    file = (await services.files.intake("shared.txt", b"shared")).id
    going = await job_with(services, file)
    async with services.database.session() as session:
        new = job_row()
        session.add(new)
        await session.flush()
        session.add(job_file(new.id, file))
        await session.flush()
        await session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))  # as when it commits

        async def remove() -> None:
            async with services.database.session() as other:
                await services.files.release(other, going)
                await other.delete(await other.get_one(JobRow, going))

        removing = asyncio.create_task(remove())
        await asyncio.sleep(0.3)
    await removing
    async with services.database.session() as session:
        assert await session.scalar(select(JobFileRow.file_id).where(JobFileRow.job_id == new.id))
