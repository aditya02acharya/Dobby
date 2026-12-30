"""The job's folder in the sandbox, filled with the files that belong there.

    supplied/<name>        files the person gave, as they are
    deliverables/<name>    the current version of each deliverable

The sandbox forgets workspaces after some days, and people change deliverables, so the folder is
brought up to date before it is used. A file the agent changed itself is left alone.
"""

from sqlalchemy import select

from dobby.sandbox.client import Sandbox
from dobby.store.blobs import Blobs
from dobby.store.session import Database
from dobby.store.tables import DeliverableRow, DeliverableVersionRow, FileRow, JobFileRow

SUPPLIED = "supplied"
DELIVERABLES = "deliverables"


class Workspace:
    def __init__(self, database: Database, blobs: Blobs, sandbox: Sandbox) -> None:
        self._database = database
        self._blobs = blobs
        self.sandbox = sandbox

    async def prepare(self, job_id: str) -> None:
        listed = await self.sandbox.list(job_id)
        present = {file.path: file.sha256 for file in listed.files}
        for path, sha, replaces in await self._wanted(job_id):
            found = present.get(path)
            if found == sha or (found is not None and found not in replaces):
                continue
            await self.sandbox.put(job_id, path, await self._blobs.get(sha))

    async def _wanted(self, job_id: str) -> list[tuple[str, str, set[str]]]:
        """Path, content and the earlier contents that may be replaced by it."""
        async with self._database.session() as session:
            files = await session.scalars(
                select(FileRow).join(JobFileRow).where(JobFileRow.job_id == job_id)
            )
            wanted = [(f"{SUPPLIED}/{file.name}", file.sha256, set[str]()) for file in files]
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
        for deliverable, shas in by_deliverable.values():
            current = shas.get(deliverable.current_version)
            if current is None:
                continue
            earlier = set(shas.values()) - {current}
            wanted.append((f"{DELIVERABLES}/{deliverable.filename}", current, earlier))
        return wanted
