"""The job's folder in the sandbox, filled with the files that belong there.

    supplied/<name>        what the person gave, as it is, under its name in the job; a project is
                           unpacked to a folder of its name
    work/<name>            a copy of each thing that is to be changed: see `workcopy.py`
    looks/<letter>/<name>  the empty base of something that is there for its look only
    sources/<number>.txt   the text of each source that was opened; data files keep their ending
    deliverables/<name>    the current version of each deliverable

The sandbox forgets workspaces after some days, and people change deliverables, so the folder is
brought up to date before it is used. A file the agent changed itself is left alone. What was taken
away, was replaced or is there for its look only is not in `supplied`, so no program finds it.
"""

import asyncio
import re
from collections.abc import Container, Iterable, Sequence
from pathlib import PurePosixPath
from typing import Protocol
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import MaterialUse, SourceKind
from dobby.core.canonical import sha256
from dobby.core.errors import Invalid
from dobby.sandbox.client import Sandbox
from dobby.sandbox.errors import (
    SandboxFileMissing,
    SandboxRefused,
    SandboxTooLarge,
    SandboxUnavailable,
)
from dobby.sandbox.models import FileList
from dobby.sources.library import Sources
from dobby.sources.material_rows import Item, items_of, unpacked
from dobby.sources.projects import cleaned
from dobby.sources.quotable import why_gone, why_not_read
from dobby.store.blobs import Blobs
from dobby.store.session import Database
from dobby.store.tables import (
    DeliverableRow,
    DeliverableVersionRow,
    JobFileRow,
    SourceRow,
    StrandRow,
)

from .base import ToolContext

_ROWS = select(JobFileRow).order_by(JobFileRow.added_at, JobFileRow.letter)

_TOO_LARGE = "too large to compare"
_MOST_NAMED = 5
_RESTART = (1, 2, 4, 8, 15)  # seconds between looks for a sandbox that may just be starting again
SUPPLIED = "supplied"
SOURCES = "sources"
LOOKS = "looks"
DELIVERABLES = "deliverables"
_DATA = (".csv", ".tsv", ".json", ".xml")  # kept as they were written, so programs can parse them


async def given_items(
    session: AsyncSession, ctx: ToolContext, *, also_replaced: bool = False
) -> list[Item]:
    """The material that this agent may use: all of it, or what an assistant was given."""
    items = await items_of(session, ctx.job_id, also_replaced=also_replaced)
    strand = await session.get(StrandRow, ctx.strand_id)
    if strand is None or not strand.materials:
        return items
    return [item for item in items if item.letter in strand.materials]


class Bases(Protocol):
    """`deliverables.looks`, as far as this needs it."""

    async def base(self, file_id: str) -> tuple[str, bytes] | None: ...


class Copies(Protocol):
    """`workcopy.WorkCopies`, as far as this needs it."""

    async def ensure(self, job_id: str) -> str: ...


class Workspace:
    def __init__(
        self,
        database: Database,
        blobs: Blobs,
        sandbox: Sandbox,
        sources: Sources,
        looks: Bases | None = None,
        copies: Copies | None = None,
    ) -> None:
        self._copies = copies
        self._database = database
        self._looks = looks
        self._blobs = blobs
        self._sources = sources
        self.sandbox = sandbox

    async def prepare(self, job_id: str, epoch: int | None = None) -> str:
        """Programs can then read what the person gave, so the job counts as having read it.

        `epoch` is the worker's claim on the job, so that one that lost it changes nothing.
        Returns in words what could not be put there. Programs may still run then, because in a
        full workspace only they can make room.
        """
        async with self._database.session() as session:
            rows = (await session.scalars(_ROWS.where(JobFileRow.job_id == job_id))).all()
            items = await items_of(session, job_id)
        supplied = [item for item in items if not why_not_read(item.row)]
        bases = await self._bases(items)
        # A base keeps the words of its masters, or of its header and footer.
        if readable := [*supplied, *(item for item, _, _ in bases)]:
            private = any(item.file.private for item in readable)
            await self._sources.mark_read(job_id, private=private, untrusted=True, epoch=epoch)
        wanted = [
            (f"{SUPPLIED}/{item.name}", item.file.sha256, set[str]())
            for item in supplied
            if not item.is_archive
        ]
        wanted += await self._opened_sources(job_id)
        wanted += await self._deliverables(job_id)
        listed = await self._listing(job_id)
        present = {file.path: file.sha256 for file in listed.files}
        await self._take_away(job_id, rows, present, complete=not listed.truncated)
        missing, reason = await self._unpack(job_id, supplied, listed)
        missing += await self._put_bases(job_id, bases, present)
        for path, sha, replaces in wanted:
            found = present.get(path)
            if found is None and listed.truncated:
                found = await self._content_of(job_id, path)
            if found == sha or (found is not None and found not in replaces):
                continue
            try:
                await self.sandbox.put(job_id, path, await self._blobs.get(sha))
            except SandboxRefused as error:
                missing.append(path)
                reason = error.message
        spoilt = await self._copies.ensure(job_id) if self._copies else ""
        if not missing:
            return spoilt
        names = ", ".join(missing[:_MOST_NAMED]) + (" and more" * (len(missing) > _MOST_NAMED))
        return f"Not up to date in the workspace: {names}. {reason}\n{spoilt}".strip()

    async def _take_away(
        self, job_id: str, rows: Sequence[JobFileRow], present: Iterable[str], *, complete: bool
    ) -> None:
        """What is not to be read any more, also where an earlier step has put it."""
        folders = {path.split("/", 2)[1] for path in present if path.startswith(f"{SUPPLIED}/")}
        for row in rows:
            name = unpacked(row.path)
            if why_not_read(row) and (name in folders or not complete):
                await self.sandbox.delete(job_id, f"{SUPPLIED}/{name}")
            if row.use != MaterialUse.LOOK or why_gone(row):
                folder = f"{LOOKS}/{row.letter}"
                if any(path.startswith(f"{folder}/") for path in present):
                    await self.sandbox.delete(job_id, folder)

    async def _unpack(
        self, job_id: str, items: Sequence[Item], listed: FileList
    ) -> tuple[list[str], str]:
        """Projects go there in one piece. Returns what could not be put there, and why."""
        present = {file.path for file in listed.files}
        missing, reason = list[str](), ""
        for item in items:
            if not item.is_archive:
                continue
            folder = f"{SUPPLIED}/{unpacked(item.name)}"
            try:
                project = await self._sources.project(item.file.sha256)
                wanted = [f"{folder}/{member.path}" for member in project.members]
                if listed.truncated and wanted and await self._content_of(job_id, wanted[-1]):
                    continue  # the last one is there, and so are those before it
                if not present.issuperset(wanted):
                    archive = await asyncio.to_thread(cleaned, self._blobs.path(item.file.sha256))
                    await self.sandbox.put_archive(job_id, folder, archive)
            except (SandboxRefused, Invalid) as error:
                missing.append(folder)
                reason = error.message
        return missing, reason

    async def _bases(self, items: Sequence[Item]) -> list[tuple[Item, str, bytes]]:
        """What new files in somebody's look start from, each with its path: its masters, without
        its words."""
        found = []
        for item in items:
            if item.use == MaterialUse.LOOK and self._looks:
                base = await self._looks.base(item.file.id)
                if base:
                    found.append((item, f"{LOOKS}/{item.letter}/{base[0]}", base[1]))
        return found

    async def _put_bases(
        self, job_id: str, bases: Sequence[tuple[Item, str, bytes]], present: Container[str]
    ) -> list[str]:
        missing = []
        for _, path, base in bases:
            if path not in present:
                try:
                    await self.sandbox.put(job_id, path, base)
                except SandboxRefused:
                    missing.append(path)
        return missing

    async def _listing(self, job_id: str) -> FileList:
        """A container that starts again is back within seconds, and no agent need hear of it."""
        for pause in _RESTART:
            try:
                return await self.sandbox.list(job_id)
            except SandboxUnavailable:
                await asyncio.sleep(pause)
        return await self.sandbox.list(job_id)

    async def _opened_sources(self, job_id: str) -> list[tuple[str, str, set[str]]]:
        """The text of what was opened, so that no program needs figures typed off a page."""
        async with self._database.session() as session:
            rows = await session.scalars(
                select(SourceRow)
                .where(SourceRow.job_id == job_id, SourceRow.kind != SourceKind.FILE)
                .order_by(SourceRow.number)
            )
            return [(source_path(row.number, row.url), row.text_sha256, set()) for row in rows]

    async def _content_of(self, job_id: str, path: str) -> str | None:
        """The hash of a file that a cut listing may have left out. None when it is not there.

        A file too large to look at is not one of ours any more, so it counts as changed.
        """
        try:
            return sha256(await self.sandbox.get(job_id, path))
        except SandboxFileMissing:
            return None
        except SandboxTooLarge:
            return _TOO_LARGE

    async def _deliverables(self, job_id: str) -> list[tuple[str, str, set[str]]]:
        """Path, content and the earlier contents that may be replaced by it."""
        async with self._database.session() as session:
            versions = await session.execute(
                select(DeliverableRow, DeliverableVersionRow)
                .join(DeliverableVersionRow)
                .where(DeliverableRow.job_id == job_id)
                .order_by(DeliverableRow.id, DeliverableVersionRow.number)
            )
            by_deliverable: dict[str, tuple[DeliverableRow, dict[int, str]]] = {}
            for deliverable, version in versions:
                _, shas = by_deliverable.setdefault(deliverable.id, (deliverable, {}))
                shas[version.number] = version.sha256
        wanted = []
        for deliverable, shas in by_deliverable.values():
            current = shas.get(deliverable.current_version)
            if current is None:
                continue
            earlier = set(shas.values()) - {current}
            wanted.append((f"{DELIVERABLES}/{deliverable.filename}", current, earlier))
        return wanted


def source_path(number: int, url: str | None) -> str:
    """Where a program finds the text of a source that was opened or that a tool returned."""
    ending = PurePosixPath(urlsplit(url or "").path).suffix.lower()
    return f"{SOURCES}/{number}{ending if ending in _DATA else '.txt'}"


def source_number(path: str) -> int | None:
    """The other way round. None for any other path."""
    match = re.fullmatch(rf"(?:\./)?{SOURCES}/(\d{{1,6}})\.\w+", path)
    return int(match[1]) if match else None


def holds_data(source_file: str) -> bool:
    return source_file.endswith(_DATA)
