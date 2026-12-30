"""The job's folder in the sandbox, filled with the files that belong there.

    supplied/<name>        files the person gave, as they are
    deliverables/<name>    the current version of each deliverable

The sandbox forgets workspaces after some days, and people change deliverables, so the folder is
brought up to date before it is used. A file the agent changed itself is left alone.
"""

from sqlalchemy import select

from dobby.core.canonical import sha256
from dobby.sandbox.client import Sandbox
from dobby.sandbox.errors import SandboxFileMissing, SandboxTooLarge
from dobby.sources.library import Sources
from dobby.store.blobs import Blobs
from dobby.store.session import Database
from dobby.store.tables import DeliverableRow, DeliverableVersionRow, FileRow, JobFileRow

_TOO_LARGE = "too large to compare"
SUPPLIED = "supplied"
DELIVERABLES = "deliverables"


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

    async def prepare(self, job_id: str) -> None:
        """Programs can then read what the person gave, so the job counts as having read it."""
        supplied = await supplied_files(self._database, job_id)
        if supplied:
            private = any(file.private for file in supplied)
            await self._sources.mark_read(job_id, private=private, untrusted=True)
        wanted = [(f"{SUPPLIED}/{file.name}", file.sha256, set[str]()) for file in supplied]
        wanted += await self._deliverables(job_id)
        listed = await self.sandbox.list(job_id)
        present = {file.path: file.sha256 for file in listed.files}
        for path, sha, replaces in wanted:
            found = present.get(path)
            if found is None and listed.truncated:
                found = await self._content_of(job_id, path)
            if found == sha or (found is not None and found not in replaces):
                continue
            await self.sandbox.put(job_id, path, await self._blobs.get(sha))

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
