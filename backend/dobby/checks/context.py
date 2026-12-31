"""What a running check has to work with."""

import asyncio
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import PurePath
from typing import Any
from zipfile import BadZipFile

from dobby.contract import Check, Claim
from dobby.core.clock import Clock
from dobby.core.errors import DobbyError
from dobby.deliverables import Changes, Deliverables
from dobby.deliverables.looks.service import Looks
from dobby.evidence import Conflicts, Evidences
from dobby.evidence.marks import markers
from dobby.evidence.review import ReviewResult
from dobby.gateway.client import ModelClient
from dobby.prompts.registry import Prompts
from dobby.sandbox.client import Sandbox
from dobby.sandbox.errors import SandboxRefused, SandboxUnavailable
from dobby.sources.fetch import Fetcher
from dobby.store.blobs import Blobs
from dobby.store.session import Database
from dobby.store.tables import DeliverableRow, DeliverableVersionRow, SourceRow

from .pages import pages_of_text
from .project import Project
from .records import JobRecords, Subject


class CannotCheck(DobbyError):
    """The check could not be made. The message says why, and `resolution` what would help. `plain`
    and `to_do` are for the person, as in `CheckResult`."""

    code = "cannot_check"

    def __init__(
        self, message: str, *, resolution: str = "", plain: str = "", to_do: str = ""
    ) -> None:
        super().__init__(message)
        self.resolution = resolution
        self.plain, self.to_do = plain, to_do


@dataclass(frozen=True)
class Bench:
    """The services that checks use."""

    database: Database
    blobs: Blobs
    changes: Changes
    clock: Clock
    conflicts: Conflicts
    deliverables: Deliverables
    evidences: Evidences
    fetcher: Fetcher
    looks: Looks
    models: ModelClient
    prompts: Prompts
    sandbox: Sandbox


@dataclass(frozen=True)
class Reviewer:
    model: str
    same_model: bool  # it would judge work of its own


@dataclass
class Round:
    """Work that several checks share, done once by whoever needs it first.

    It lasts for one stage, because the work may be another one when the next stage begins.
    """

    _started: dict[object, asyncio.Task[Any]] = field(default_factory=dict)

    async def once[T](self, key: object, work: Callable[[], Awaitable[T]]) -> T:
        if key not in self._started:

            async def begin() -> T:
                return await work()

            self._started[key] = asyncio.create_task(begin())
        # Shielded, because another check may still be waiting for the same thing.
        return await asyncio.shield(self._started[key])

    async def end(self) -> None:
        for task in self._started.values():
            task.cancel()
        await asyncio.gather(*self._started.values(), return_exceptions=True)


@dataclass(frozen=True)
class CheckContext:
    bench: Bench
    round: Round
    check_id: str
    subject: Subject
    reviewer: Reviewer
    measured: tuple[Check, ...] = ()  # results of the code checks, for reviewers

    @property
    def records(self) -> JobRecords:
        return self.subject.records

    @property
    def deliverable(self) -> DeliverableRow:
        if self.subject.deliverable is None:
            raise ValueError("This check is not about one deliverable.")
        return self.subject.deliverable

    def version_of(self, deliverable: DeliverableRow) -> DeliverableVersionRow:
        version = self.records.version(deliverable)
        if version is None:
            raise CannotCheck(
                f"“{deliverable.title}” has not been written yet.",
                resolution="it has been written",
                plain=f"“{deliverable.title}” was not written.",
                to_do="Tell Dobby to write it.",
            )
        return version

    async def data(self, deliverable: DeliverableRow | None = None) -> bytes:
        return await self.bench.blobs.get(self.version_of(deliverable or self.deliverable).sha256)

    async def text(self, deliverable: DeliverableRow | None = None) -> str:
        """The words of the version under check, markers included."""
        chosen = deliverable or self.deliverable
        number = self.version_of(chosen).number

        async def read() -> str:
            return await self.bench.deliverables.text(self.records.job.id, chosen.id, number)

        return await self.round.once(("text", chosen.id, number), read)

    async def project(self, deliverable: DeliverableRow | None = None) -> Project:
        """The files in it: those of an archive, or the one file it is."""
        chosen = deliverable or self.deliverable
        data = await self.data(chosen)

        async def read() -> Project:
            try:
                return await asyncio.to_thread(Project.read, chosen.filename, data)
            except (ValueError, BadZipFile) as error:
                raise CannotCheck(
                    str(error), resolution="the archive opens and is small enough to look through"
                ) from error

        return await self.round.once(("project", chosen.id), read)

    async def pages(self, deliverable: DeliverableRow | None = None) -> list[bytes]:
        """An image of each page as the recipient sees it."""
        chosen = deliverable or self.deliverable
        row = await self._drawn(chosen)

        async def read() -> list[bytes]:
            return [await self.bench.blobs.get(sha) for sha in row.pages]

        return await self.round.once(("pages", chosen.id, row.number), read)

    async def pages_of_text(self) -> int:
        """How many pages there are before those with nothing but source notes."""
        row = await self._drawn(self.deliverable)
        if not row.pdf_sha256:
            return len(row.pages)
        return await asyncio.to_thread(pages_of_text, await self.bench.blobs.get(row.pdf_sha256))

    async def _drawn(self, chosen: DeliverableRow) -> DeliverableVersionRow:
        number = self.version_of(chosen).number

        async def render() -> DeliverableVersionRow:
            await self.bench.deliverables.render(chosen.id, number)
            async with self.bench.database.session() as session:
                row = await session.get(DeliverableVersionRow, (chosen.id, number))
            if row is None or not row.pages:
                raise CannotCheck(
                    f"The pages could not be drawn. {row.render_note if row else ''}".strip(),
                    resolution="the file renders to pages and they have been looked at",
                )
            return row

        return await self.round.once(("drawn", chosen.id, number), render)

    async def source_text(self, source: SourceRow) -> str:
        async def read() -> str:
            return await self.bench.blobs.get_text(source.text_sha256)

        return await self.round.once(("source", source.id), read)

    async def claims(self) -> list[Claim]:
        """The claims that the text under check refers to, and those that they follow from."""
        return await self._used(await self.round.once("claims", self._claims))

    async def reviewed_claims(self) -> tuple[list[Claim], ReviewResult]:
        """`claims`, after the reviewer has judged whatever was not judged yet."""

        async def review() -> tuple[list[Claim], ReviewResult]:
            result = await self.bench.evidences.review(self.records.job.id, self.reviewer.model)
            return await self._claims(), result

        every, result = await self.round.once("claim review", review)
        return await self._used(every), result

    async def _used(self, every: list[Claim]) -> list[Claim]:
        by_number = {claim.number: claim for claim in every}
        used: set[int] = set()
        waiting = markers(await self.text())
        while waiting:
            number = waiting.pop()
            if number in by_number and number not in used:
                used.add(number)
                waiting += by_number[number].inputs
        return [claim for claim in every if claim.number in used]

    async def _claims(self) -> list[Claim]:
        return await self.bench.evidences.of_job(self.records.job.id)

    async def delivered(self, fmt: str) -> bytes:
        """The version under check as the recipient gets it, once the job is complete."""
        chosen = self.deliverable
        if PurePath(chosen.filename).suffix.lower() == f".{fmt}":
            return await self.data()
        number = self.version_of(chosen).number

        async def export() -> bytes:
            return await self.bench.deliverables.finished(chosen.id, number, fmt)

        return await self.round.once(("export", chosen.id, number, fmt), export)

    @asynccontextmanager
    async def workspace(self) -> AsyncGenerator[Workspace]:
        """A sandbox workspace that no program of the job can reach, removed afterwards."""
        name = self.check_id
        try:
            yield Workspace(self.bench.sandbox, name)
        finally:
            try:
                await self.bench.sandbox.clear(name)
            except SandboxUnavailable, SandboxRefused:
                pass  # what the check found stands; the sandbox removes unused workspaces by itself


@dataclass(frozen=True)
class Workspace:
    sandbox: Sandbox
    id: str

    async def put(self, path: str, data: bytes) -> None:
        await self.sandbox.put(self.id, path, data)

    async def put_beside(self, folder: str, name: str, data: bytes) -> None:
        """Where the agent's own programs find it, and where somebody who received it would."""
        await self.put(f"{folder}/{name}", data)
        await self.put(name, data)
