"""Gathers everything an exported file needs: the version, its claims and sources, and its state."""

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

from .exports import Exported, Original
from .exports.label import Label, label_for
from .exports.making import Making
from .formats import MARKDOWN, ending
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
        self._making = Making()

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
        return await self._making.make(original, fmt)

    async def labelled(self, pdf: bytes, label: Label) -> bytes:
        return await self._making.labelled(pdf, label)

    async def printable(self, original: Original) -> Printable:
        fmt = ending(original.filename).removeprefix(".") or "file"
        if ending(original.filename) in MARKDOWN:
            fmt = "pptx" if original.kind == "slides" else "docx"
        file = await self.export(replace(original, label=None), fmt)
        return Printable(file, sha256(file.data))
