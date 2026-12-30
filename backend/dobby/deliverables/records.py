"""Deliverables as they are stored, and as people and programs outside see them."""

from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Deliverable, DeliverableVersion, LockedPassage
from dobby.core.errors import NotFound
from dobby.store.tables import (
    DeliverableRow,
    DeliverableVersionRow,
    JobFileRow,
    JobRow,
    LockedPassageRow,
)

from .formats import formats_of


@dataclass(frozen=True)
class Record:
    row: DeliverableRow
    versions: list[DeliverableVersionRow] = field(default_factory=list)  # by number
    locks: list[LockedPassageRow] = field(default_factory=list)
    letters: Mapping[str, str] = field(default_factory=dict)  # of the material, by file id

    def version(self, number: int | None = None) -> DeliverableVersionRow:
        """`None` means the current one."""
        wanted = self.row.current_version if number is None else number
        found = next((each for each in self.versions if each.number == wanted), None)
        if found is None:
            missing = (
                "has not been written yet" if not self.versions else f"has no version {wanted}"
            )
            raise NotFound(f"{self.row.filename} {missing}.")
        return found

    @property
    def current(self) -> DeliverableVersionRow | None:
        return self.version() if self.row.current_version else None

    def as_contract(self) -> Deliverable:
        row = self.row
        return Deliverable(
            id=row.id,
            kind=row.kind,
            title=row.title,
            filename=row.filename,
            media_type=row.media_type,
            current_version=row.current_version,
            versions=[DeliverableVersion.model_validate(each) for each in self.versions],
            locked=[LockedPassage.model_validate(each) for each in self.locks],
            stale_reason=row.stale_reason,
            formats=formats_of(row.kind, row.filename) if self.versions else [],
            base=self.letters.get(row.base_file_id or ""),
            look=self.letters.get(row.look_file_id or ""),
            repairs=row.repairs,
            covers=[self.letters[each] for each in row.covers_file_ids if each in self.letters],
        )


async def load_records(session: AsyncSession, job_id: str) -> list[Record]:
    """All of a job, oldest first."""
    rows = await session.scalars(
        select(DeliverableRow)
        .where(DeliverableRow.job_id == job_id)
        .order_by(DeliverableRow.created_at, DeliverableRow.id)
    )
    return await _with_details(session, rows.all())


async def load_record(
    session: AsyncSession, deliverable_id: str, *, job_id: str | None = None, lock: bool = False
) -> Record:
    """With `job_id`, only if it belongs to that job. With `lock`, nobody else can add a version."""
    query = select(DeliverableRow).where(DeliverableRow.id == deliverable_id)
    if job_id is not None:
        query = query.where(DeliverableRow.job_id == job_id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    row = await session.scalar(query)
    if row is None:
        raise NotFound("There is no such deliverable.")
    [record] = await _with_details(session, [row])
    return record


async def _with_details(session: AsyncSession, rows: Sequence[DeliverableRow]) -> list[Record]:
    ids = [row.id for row in rows]
    versions: dict[str, list[DeliverableVersionRow]] = defaultdict(list)
    locks: dict[str, list[LockedPassageRow]] = defaultdict(list)
    for version in await session.scalars(
        select(DeliverableVersionRow)
        .where(DeliverableVersionRow.deliverable_id.in_(ids))
        .order_by(DeliverableVersionRow.number)
    ):
        versions[version.deliverable_id].append(version)
    for lock in await session.scalars(
        select(LockedPassageRow)
        .where(LockedPassageRow.deliverable_id.in_(ids))
        .order_by(LockedPassageRow.created_at, LockedPassageRow.id)
    ):
        locks[lock.deliverable_id].append(lock)
    letters = await _letters(session, {row.job_id for row in rows if _promises(row)})
    return [Record(row, versions[row.id], locks[row.id], letters) for row in rows]


def _promises(row: DeliverableRow) -> bool:
    return bool(row.base_file_id or row.look_file_id or row.covers_file_ids)


async def _letters(session: AsyncSession, job_ids: Collection[str]) -> dict[str, str]:
    if not job_ids:
        return {}
    query = select(JobFileRow.file_id, JobFileRow.letter).where(JobFileRow.job_id.in_(job_ids))
    return dict((await session.execute(query)).all())


async def lock_job(session: AsyncSession, job_id: str) -> None:
    """Everything that changes a job's claims, facts or deliverables takes this lock first."""
    query = select(JobRow.id).where(JobRow.id == job_id).with_for_update(key_share=True)
    if await session.scalar(query) is None:
        raise NotFound("There is no such job.")


async def free_name(session: AsyncSession, job_id: str, name: str) -> str:
    """The name, or `report-2.md` when another deliverable of the job has it."""
    query = select(DeliverableRow.filename).where(DeliverableRow.job_id == job_id)
    taken = {each.casefold() for each in await session.scalars(query)}
    path = PurePosixPath(name)
    number = 2
    while name.casefold() in taken:
        name = f"{path.stem}-{number}{path.suffix}"
        number += 1
    return name
