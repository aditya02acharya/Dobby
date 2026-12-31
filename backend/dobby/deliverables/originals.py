"""Gathers everything an exported file needs: the version, its claims and sources, and its state."""

import asyncio
import gc
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from zoneinfo import ZoneInfo

from sqlalchemy import select

from dobby.contract import JobStatus
from dobby.core.canonical import sha256
from dobby.evidence.records import load_claims
from dobby.sources.material_rows import items_of
from dobby.store.blobs import Blobs
from dobby.store.session import Database
from dobby.store.tables import (
    DeliverableVersionRow,
    JobRow,
    OutcomeRow,
    SettingsRow,
    SourceRow,
)

from .exports import Exported, Original, export
from .exports.label import label_for
from .formats import MARKDOWN, OFFICE, ending
from .looks.service import Looks
from .records import load_record


@dataclass(frozen=True)
class Printable:
    """The file that pages are drawn from. The label comes later: it changes when the job ends."""

    file: Exported
    sha256: str


@dataclass(frozen=True)
class Loaded:
    version: DeliverableVersionRow
    original: Original


class Originals:
    def __init__(self, database: Database, blobs: Blobs, looks: Looks) -> None:
        self._database = database
        self._blobs = blobs
        self._looks = looks
        # One large file at a time fits into the API's memory. Always the same thread, because what
        # it frees is kept for its own next one.
        self._opening = ThreadPoolExecutor(1, "opening")

    async def load(self, deliverable_id: str, number: int) -> Loaded:
        async with self._database.session() as session:
            record = await load_record(session, deliverable_id)
            version = record.version(number)
            row = record.row
            claims = await load_claims(session, row.job_id)
            sources = await session.scalars(select(SourceRow).where(SourceRow.job_id == row.job_id))
            by_id = {source.id: source for source in sources}
            items = await items_of(session, row.job_id, also_replaced=True)
            job = await session.get_one(JobRow, row.job_id)
            outcome = await session.scalar(
                select(OutcomeRow)
                .where(OutcomeRow.job_id == job.id, OutcomeRow.round == job.round)
                .order_by(OutcomeRow.decided_at.desc())
                .limit(1)
            )
            settings = await session.get(SettingsRow, 1)
        pictures = {
            name: await self._blobs.get(sha)
            for name, sha in zip(version.picture_names, version.pictures, strict=True)
        }
        look = await self._looks.promised(row.job_id, row.id)
        # A version from before the passages were locked is still worth exporting.
        is_current = number == row.current_version
        original = Original(
            kind=row.kind,
            title=row.title,
            filename=row.filename,
            data=await self._blobs.get(version.sha256),
            text=await self._blobs.get_text(version.text_sha256) if version.text_sha256 else "",
            written_at=version.created_at,
            claims={claim.row.number: claim for claim in claims},
            sources=by_id,
            files={item.letter: item.name for item in items},
            pictures=pictures,
            locked=[each.text for each in record.locks if not each.removed] if is_current else [],
            label=label_for(JobStatus(job.status), outcome.gaps if outcome else []),
            pattern=look.pattern if look else None,
            zone=ZoneInfo(settings.data.get("timezone", "UTC") if settings else "UTC"),
        )
        return Loaded(version, original)

    async def export(self, original: Original, fmt: str) -> Exported:
        return await self.one_at_a_time(_exported, original, fmt)

    async def one_at_a_time[*Ts, T](self, open_it: Callable[[*Ts], T], *args: *Ts) -> T:
        return await asyncio.get_running_loop().run_in_executor(self._opening, open_it, *args)

    async def printable(self, original: Original) -> Printable:
        fmt = ending(original.filename).removeprefix(".") or "file"
        if ending(original.filename) in MARKDOWN:
            fmt = "pptx" if original.kind == "slides" else "docx"
        file = await self.export(replace(original, label=None), fmt)
        return Printable(file, sha256(file.data))


def _exported(original: Original, fmt: str) -> Exported:
    try:
        return export(original, fmt)
    finally:
        # The Office libraries leave their documents in circles, which Python clears away at some
        # later time. By then the next one may be open as well.
        if ending(original.filename) in OFFICE:
            gc.collect()
