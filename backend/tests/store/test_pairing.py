"""Files that lie beside another database are somebody's only copy, and are never cleaned up."""

import asyncio
import os
import shutil
from collections.abc import AsyncGenerator, Generator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import SecretStr

from dobby.core.config import Settings
from dobby.services import Services, build_services
from dobby.store.accept_files import accept
from dobby.store.tables import InstallationRow
from tests.support import postgres
from tests.support.clock import FakeClock
from tests.support.company import add_job
from tests.support.rows import job_file


@dataclass
class Machine:
    """Volumes, and Dobby started on them as often as needed."""

    server: str
    empty: str
    folder: Path
    clock: FakeClock
    databases: list[str] = field(default_factory=list)

    def database(self, copy_of: str = "") -> str:
        """A volume that is new, or as a restored dump leaves it."""
        name = f"dobby_pairing_{len(self.databases)}_{os.getpid()}"
        self.databases.append(name)
        postgres.create_database(self.server, name, template=copy_of or self.empty)
        return name

    def files(self, name: str) -> Path:
        return self.folder / name

    @asynccontextmanager
    async def started(self, database: str, files: str) -> AsyncGenerator[Services]:
        settings = Settings(
            database_url=SecretStr(self.server.rpartition("/")[0] + f"/{database}"),
            blob_dir=self.files(files),
            key_file=self.folder / "keys" / "master.json",
        )
        services = build_services(settings, self.clock)
        await services.prepare()
        try:
            yield services
        finally:
            await services.close()


@pytest.fixture
def machine(
    postgres_url: str, template: str, tmp_path: Path, clock: FakeClock
) -> Generator[Machine]:
    machine = Machine(postgres_url, template, tmp_path, clock)
    yield machine
    for name in machine.databases:
        postgres.drop_database(postgres_url, name)


async def _with_a_job(services: Services) -> tuple[str, str]:
    """A job with a file, both from long ago. Their ids, the file's by its content."""
    [owner] = await services.people.everyone()
    job = await add_job(services, owner)
    file = await services.files.intake("offer.txt", b"What Birch offers", owner.id)
    async with services.database.session() as session:
        session.add(job_file(job.id, file.id, file.name))
    await services.blobs.put(b"nobody needs this")
    _age(services)
    return job.id, file.sha256


def _age(services: Services) -> None:
    old = (services.clock.now() - timedelta(days=30)).timestamp()
    for sha in _stored(services):
        os.utime(services.blobs.path(sha), (old, old))


def _stored(services: Services) -> set[str]:
    return set(services.blobs.stored_before(datetime.max.replace(tzinfo=UTC)))


async def _clean_up(services: Services) -> dict[str, str]:
    """Health, as people read it."""
    return {part.name: part.detail for part in (await services.system.read()).parts}


async def test_the_database_and_its_own_files(machine: Machine):
    database = machine.database()
    async with machine.started(database, "files") as services:
        _, file = await _with_a_job(services)
    async with machine.started(database, "files") as services:
        assert "Clean-up" not in await _clean_up(services), "nothing to say"
        assert await services.garbage.run() >= 1
        assert file in _stored(services)


async def test_the_files_of_the_last_job_still_go(machine: Machine):
    async with machine.started(machine.database(), "files") as services:
        job, file = await _with_a_job(services)
        [owner] = await services.people.everyone()
        await services.jobs.delete(job, owner)
        await services.garbage.run()
        assert file not in _stored(services)


async def test_a_new_database_beside_old_files(machine: Machine, caplog):
    """Also once it has jobs of its own, which counting its rows would take for a good sign."""
    async with machine.started(machine.database(), "files") as services:
        await _with_a_job(services)
        before = _stored(services)
    async with machine.started(machine.database(), "files") as services:
        await _with_a_job(services)
        await services.blobs.put(b"more")
        _age(services)
        assert await services.garbage.run() == 0
        assert before < _stored(services)
        assert "This database is new" in (await _clean_up(services))["Clean-up"]
        assert "Nothing is cleaned up. This database is new" in caplog.text


async def test_files_that_do_not_say_whose_they_are(machine: Machine):
    database = machine.database()
    async with machine.started(database, "files") as services:
        await _with_a_job(services)
    (machine.files("files") / "installation").unlink()
    async with machine.started(database, "files") as services:
        before = _stored(services)
        assert await services.garbage.run() == 0
        assert _stored(services) == before
        assert "do not say" in (await _clean_up(services))["Clean-up"]


async def test_restoring_the_files_first(machine: Machine):
    old = machine.database()
    async with machine.started(old, "old") as services:
        _, file = await _with_a_job(services)
        before = _stored(services)
    # The new machine ran for a while, and has an identity and files of its own.
    new = machine.database()
    async with machine.started(new, "new") as services:
        await services.blobs.put(b"from the new machine")
        _age(services)
    shutil.copytree(machine.files("old"), machine.files("new"), dirs_exist_ok=True)
    async with machine.started(new, "new") as services:
        _age(services)
        assert await services.garbage.run() == 0
        assert before < _stored(services)
        assert "belong to another database" in (await _clean_up(services))["Clean-up"]
    async with machine.started(machine.database(copy_of=old), "new") as services:
        assert "Clean-up" not in await _clean_up(services)
        assert await services.garbage.run() >= 2, "what neither installation needs"
        assert file in _stored(services)


async def test_restoring_the_database_first(machine: Machine):
    old = machine.database()
    async with machine.started(old, "old") as services:
        _, file = await _with_a_job(services)
    restored = machine.database(copy_of=old)
    async with machine.started(restored, "new") as services:
        assert await services.garbage.run() == 0
        assert "Clean-up" not in await _clean_up(services)
    shutil.copytree(machine.files("old"), machine.files("new"), dirs_exist_ok=True)
    async with machine.started(restored, "new") as services:
        assert await services.garbage.run() >= 1
        assert file in _stored(services)


async def test_a_database_beside_the_files_of_another_installation(machine: Machine):
    async with machine.started(machine.database(), "files") as services:
        await _with_a_job(services)
        before = _stored(services)
    other = machine.database()
    async with machine.started(other, "elsewhere"):
        pass
    async with machine.started(other, "files") as services:
        assert await services.garbage.run() == 0
        assert _stored(services) == before


async def test_a_person_can_accept_the_files_as_they_are(machine: Machine):
    async with machine.started(machine.database(), "files") as services:
        await _with_a_job(services)
        before = _stored(services)
    async with machine.started(machine.database(), "files") as services:
        said = await accept(services.database, services.blobs, sure=False)
        assert f"{len(before)} of the {len(before)} stored files belong to nothing" in said
        assert await services.garbage.run() == 0, "it was only a question"

        assert (await accept(services.database, services.blobs, sure=True)).startswith("Accepted.")
        assert "Clean-up" not in await _clean_up(services)
        assert await services.garbage.run() == len(before)
        assert "nothing to accept" in await accept(services.database, services.blobs, sure=True)


async def test_accepted_files_are_strangers_to_the_database_they_came_from(machine: Machine):
    """It may be restored later. Then what it needs and what is there have to be compared again."""
    old = machine.database()
    async with machine.started(old, "files") as services:
        await _with_a_job(services)
    async with machine.started(machine.database(), "files") as services:
        await accept(services.database, services.blobs, sure=True)
    async with machine.started(old, "files") as services:
        assert await services.garbage.run() == 0
        assert "another database" in (await _clean_up(services))["Clean-up"]


async def test_processes_that_start_together_agree(machine: Machine):
    database = machine.database()
    async with (
        machine.started(database, "files") as one,
        machine.started(database, "files") as other,
    ):
        for services in (one, other):
            shutil.rmtree(machine.files("files"), ignore_errors=True)
            async with services.database.session() as session:
                if row := await session.get(InstallationRow, 1):
                    await session.delete(row)
        await asyncio.gather(one.pairing.prepare(), other.pairing.prepare())
        async with one.database.session() as session:
            assert await one.pairing.problem(session) == ""


async def test_a_crash_between_the_two_marks(machine: Machine, monkeypatch):
    """The database is marked first. Until the files are too, nothing is deleted."""

    def crash(*_: object) -> None:
        raise OSError("The power went")

    database = machine.database()
    with monkeypatch.context() as broken:
        broken.setattr("dobby.store.blobs.Blobs.identify", crash)
        with pytest.raises(OSError, match="power"):
            async with machine.started(database, "files"):
                pass
    async with machine.started(database, "files") as services:
        assert "Clean-up" not in await _clean_up(services), "the next start completes it"
        await _with_a_job(services)
        before = _stored(services)
    async with machine.started(machine.database(), "files") as services:
        with monkeypatch.context() as broken:
            broken.setattr("dobby.store.blobs.Blobs.identify", crash)
            with pytest.raises(OSError, match="power"):
                await accept(services.database, services.blobs, sure=True)
        assert await services.garbage.run() == 0
        assert _stored(services) == before
        assert (await accept(services.database, services.blobs, sure=True)).startswith("Accepted.")
