import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from dobby.contract import DeliverableKind, StrandRole
from dobby.core.errors import NotFound, Unavailable
from dobby.store.blobs import Blobs
from dobby.store.tables import (
    DeliverableRow,
    DeliverableVersionRow,
    FileRow,
    LookRow,
    MessageKind,
    MessageRow,
    StrandRow,
    ToolCallRow,
)
from tests.support.rows import MOMENT, job_row


@pytest.fixture
def blobs(tmp_path: Path) -> Blobs:
    return Blobs(tmp_path / "blobs")


async def test_equal_contents_are_stored_once(blobs: Blobs, tmp_path: Path):
    first, second = await blobs.put(b"report"), await blobs.put(b"report")
    assert first == second
    assert await blobs.get(first) == b"report"
    assert [p for p in (tmp_path / "blobs").rglob("*") if p.is_file()] == [blobs.path(first)]


@pytest.mark.parametrize(
    "name", ["../../etc/passwd", "a" * 63, "A" * 64, "g" * 64, "a" * 64 + "\n"]
)
async def test_only_a_hash_names_a_file(blobs: Blobs, name: str):
    with pytest.raises(NotFound):
        await blobs.get(name)


async def test_missing_and_damaged_files_are_different_errors(blobs: Blobs):
    with pytest.raises(NotFound):
        await blobs.get("a" * 64)
    sha = await blobs.put(b"report")
    blobs.path(sha).write_bytes(b"rep0rt")
    with pytest.raises(Unavailable, match="damaged"):
        await blobs.get(sha)


async def test_only_old_contents_that_nothing_uses_are_removed(database, services, clock):
    blobs = services.blobs
    used, page, unused, recent = [
        await blobs.put(data) for data in (b"used", b"page", b"unused", b"recent")
    ]
    async with database.session() as session:
        job = job_row()
        session.add(job)
        deliverable = DeliverableRow(
            job_id=job.id, kind=DeliverableKind.DOCUMENT, title="Report", filename="report.md",
            media_type="text/markdown", created_at=clock.now(),
        )  # fmt: skip
        session.add(deliverable)
        session.add(
            DeliverableVersionRow(
                deliverable_id=deliverable.id, number=1, author="agent", size_bytes=4,
                sha256=used, pages=[page], created_at=clock.now(),
            )
        )  # fmt: skip
    old = (clock.now() - timedelta(days=2)).timestamp()
    for sha in (used, page, unused):
        os.utime(blobs.path(sha), (old, old))
    os.utime(blobs.path(recent), (clock.now().timestamp(),) * 2)

    collector = services.garbage
    assert await collector.run() == 1
    assert _stored(blobs) == {used, page, recent}

    async with database.session() as session:
        await session.delete(await session.get_one(type(job), job.id))
    assert await collector.run() == 2
    assert _stored(blobs) == {recent}


async def test_a_picture_that_an_agent_looked_at_stays_with_its_job(database, services, clock):
    blobs = services.blobs
    pictures = [await blobs.put(data) for data in (b"page 1", b"page 2")]
    async with database.session() as session:
        job = job_row()
        session.add(job)
        await session.flush()
        strand = StrandRow(
            job_id=job.id, role=StrandRole.LEAD, title="Lead", model="m", created_at=clock.now()
        )
        session.add(strand)
        await session.flush()
        message = MessageRow(
            job_id=job.id,
            strand_id=strand.id,
            position=1,
            role="assistant",
            kind=MessageKind.SAID,
            raw={},
            created_at=clock.now(),
        )
        session.add(message)
        await session.flush()
        first, second = pictures
        kept = ({"pictures": [{"sha256": first}]}, {"looked": {"sha256": second}}, {})
        for number, data in enumerate(kept):
            session.add(
                ToolCallRow(
                    job_id=job.id, number=number, strand_id=strand.id, message_id=message.id,
                    call_id=f"c{number}", step=1, tool="look_at", arguments={}, effect=False,
                    data=data,
                )
            )  # fmt: skip
    old = (clock.now() - timedelta(days=2)).timestamp()
    for sha in pictures:
        os.utime(blobs.path(sha), (old, old))
    assert await services.garbage.run() == 0
    async with database.session() as session:
        await session.delete(await session.get_one(type(job), job.id))
    assert await services.garbage.run() == 2


async def test_a_look_goes_with_the_last_file_of_its_content(database, services, clock):
    blobs = services.blobs
    file = await services.files.intake("deck.pptx", b"a deck")
    base = await blobs.put(b"its base")
    look = LookRow(file_sha256=file.sha256, reader=1, look={}, base_sha256=base, created_at=MOMENT)
    async with database.session() as session:
        session.add(look)
    old = (clock.now() - timedelta(days=2)).timestamp()
    for path in blobs.path(base).parent.parent.rglob("*"):
        os.utime(path, (old, old))
    collector = services.garbage
    assert await collector.run() == 0
    async with database.session() as session:
        await session.delete(await session.get_one(FileRow, file.id))
    assert await collector.run() >= 2
    with pytest.raises(NotFound):
        await blobs.get(base)


def _stored(blobs: Blobs) -> set[str]:
    return set(blobs.stored_before(datetime.max.replace(tzinfo=UTC)))


async def test_storing_again_saves_contents_from_a_clean_up_under_way(blobs: Blobs, clock):
    sha = await blobs.put(b"report")
    old = clock.now().timestamp() - 1000
    os.utime(blobs.path(sha), (old, old))
    assert sha in list(blobs.stored_before(clock.now()))
    await blobs.put(b"report")
    blobs.delete_if_stored_before(sha, clock.now() - timedelta(days=3650))
    assert await blobs.get(sha) == b"report"
