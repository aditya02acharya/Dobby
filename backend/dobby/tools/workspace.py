"""The job's folder in the sandbox, filled with the files that belong there.

    supplied/<name>        files the person gave, as they are
    sources/<number>.txt   the text of each source that was opened; data files keep their ending
    deliverables/<name>    the current version of each deliverable

The sandbox forgets workspaces after some days, and people change deliverables, so the folder is
brought up to date before it is used. A file the agent changed itself is left alone.
"""

import asyncio
import re
from pathlib import PurePosixPath
from urllib.parse import urlsplit

from sqlalchemy import select

from dobby.contract import SourceKind
from dobby.core.canonical import sha256
from dobby.sandbox.client import Sandbox
from dobby.sandbox.errors import (
    SandboxFileMissing,
    SandboxRefused,
    SandboxTooLarge,
    SandboxUnavailable,
)
from dobby.sandbox.models import FileList
from dobby.sources.library import Sources
from dobby.store.blobs import Blobs
from dobby.store.session import Database
from dobby.store.tables import (
    DeliverableRow,
    DeliverableVersionRow,
    FileRow,
    JobFileRow,
    SourceRow,
)

_TOO_LARGE = "too large to compare"
_MOST_NAMED = 5
_RESTART = (1, 2, 4, 8, 15)  # seconds between looks for a sandbox that may just be starting again
SUPPLIED = "supplied"
SOURCES = "sources"
DELIVERABLES = "deliverables"
_DATA = (".csv", ".tsv", ".json", ".xml")  # kept as they were written, so programs can parse them


async def supplied_files(database: Database, job_id: str) -> list[FileRow]:
    async with database.session() as session:
        rows = await session.scalars(
            select(FileRow).join(JobFileRow).where(JobFileRow.job_id == job_id).order_by(FileRow.id)
        )
        return list(rows)


class Workspace:
    def __init__(
        self, database: Database, blobs: Blobs, sandbox: Sandbox, sources: Sources
    ) -> None:
        self._database = database
        self._blobs = blobs
        self._sources = sources
        self.sandbox = sandbox

    async def prepare(self, job_id: str, epoch: int | None = None) -> str:
        """Programs can then read what the person gave, so the job counts as having read it.

        `epoch` is the worker's claim on the job, so that one that lost it changes nothing.
        Returns in words what could not be put there. Programs may still run then, because in a
        full workspace only they can make room.
        """
        supplied = await supplied_files(self._database, job_id)
        if supplied:
            private = any(file.private for file in supplied)
            await self._sources.mark_read(job_id, private=private, untrusted=True, epoch=epoch)
        wanted = [(f"{SUPPLIED}/{file.name}", file.sha256, set[str]()) for file in supplied]
        wanted += await self._opened_sources(job_id)
        wanted += await self._deliverables(job_id)
        listed = await self._listing(job_id)
        present = {file.path: file.sha256 for file in listed.files}
        missing, reason = list[str](), ""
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
        if not missing:
            return ""
        names = ", ".join(missing[:_MOST_NAMED]) + (" and more" * (len(missing) > _MOST_NAMED))
        return f"Not up to date in the workspace: {names}. {reason}"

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
