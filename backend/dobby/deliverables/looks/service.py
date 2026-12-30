"""Keeps what the looks of files are, for whoever builds something that follows one."""

import base64
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Look, MaterialUse
from dobby.core.clock import Clock
from dobby.core.ids import new_id
from dobby.core.limited import LimitedProcess
from dobby.deliverables.exports.look import Pattern
from dobby.sources.material_rows import Item, items_of
from dobby.store.blobs import Blobs
from dobby.store.session import Database
from dobby.store.tables import DeliverableRow, FileRow, LookRow

from .words import Words

# Raise it when the readers find something else in the same file. Every look is then read again.
READER = 1
_CHILD = "dobby.deliverables.looks.child"
_TOO_LARGE = "The look could not be read: the file takes too much time or memory."
_AGAIN = timedelta(hours=1)  # after which that is tried again: the machine may just have been busy


@dataclass(frozen=True)
class Given:
    """The look that a deliverable was promised, as things stand now."""

    item: Item
    pattern: Pattern | None  # None when the file could not be read
    problem: str


class Looks:
    def __init__(self, database: Database, blobs: Blobs, clock: Clock) -> None:
        self._database = database
        self._blobs = blobs
        self._clock = clock
        self._process = LimitedProcess()

    async def of_file(self, file: FileRow) -> LookRow | None:
        """Reads it on first use. None for a file that is neither slides nor a Word document."""
        if not file.has_look:
            return None
        known = select(LookRow).where(LookRow.file_sha256 == file.sha256, LookRow.reader == READER)
        async with self._database.session() as session:
            row = await session.scalar(known)
        if row and (row.problem != _TOO_LARGE or self._clock.now() < row.created_at + _AGAIN):
            return row
        found = await self._read(file.sha256)
        added = insert(LookRow).values(found)
        kept = added.on_conflict_do_update(  # somebody else may have been faster, or had no luck
            index_elements=[LookRow.file_sha256, LookRow.reader],
            set_={name: added.excluded[name] for name in found if name != "id"},
            where=LookRow.problem == _TOO_LARGE,
        )
        async with self._database.session() as session:
            await session.execute(kept)
            return await session.scalar(known)

    async def base(self, file_id: str) -> tuple[str, bytes] | None:
        """The name and the content of an empty file in this look, for programs to start from."""
        async with self._database.session() as session:
            file = await session.get(FileRow, file_id)
        row = await self.of_file(file) if file else None
        if row is None or row.base_sha256 is None:
            return None
        return row.base_name, await self._blobs.get(row.base_sha256)

    async def promised(self, job_id: str, deliverable_id: str) -> Given | None:
        """The look that a deliverable was promised."""
        async with self._database.session() as session:
            row = await session.get_one(DeliverableRow, deliverable_id)
        return await self.given(job_id, row.look_file_id) if row.look_file_id else None

    async def given(self, job_id: str, file_id: str) -> Given | None:
        """None when a person has said since that this file is there for something else."""
        async with self._database.session() as session:
            items = await items_of(session, job_id, also_replaced=True)
        item = in_its_place(items, file_id)
        if item is None or item.use != MaterialUse.LOOK:
            return None
        row = await self.of_file(item.file)
        if row is None:
            return Given(
                item, None, "The look could not be read: it is no PowerPoint or Word file."
            )
        if row.base_sha256 is None:
            return Given(item, None, row.problem)
        base = await self._blobs.get(row.base_sha256)
        return Given(item, Pattern(Look.model_validate(row.look), base), "")

    async def words(self, file: FileRow) -> Words | None:
        """What it says apart from its look. None when that cannot be found out."""
        read = json.loads(await self._ask("words", file.sha256) or "{}")
        return None if "passages" not in read else Words(**read)

    async def _ask(self, what: str, sha256: str) -> bytes | None:
        request = f"{what}\n{self._blobs.path(sha256).absolute()}"
        return await self._process.run(_CHILD, request.encode())

    async def _read(self, sha256: str) -> dict[str, object]:
        found: dict[str, object] = {
            "id": new_id("lok"),
            "file_sha256": sha256,
            "reader": READER,
            "look": {},
            "base_sha256": None,
            "base_name": "",
            "pictures": [],  # they are in the base
            "problem": "",
            "created_at": self._clock.now(),
        }
        answer = await self._ask("look", sha256)
        if answer is None:
            return found | {"problem": _TOO_LARGE}
        read = json.loads(answer)
        if problem := read.get("problem"):
            return found | {"problem": problem}
        base = await self._blobs.put(base64.b64decode(read["base"]))
        return found | {"look": read["look"], "base_sha256": base, "base_name": read["name"]}


async def looks_read(session: AsyncSession, items: Sequence[Item]) -> dict[str, Look]:
    """Of those that are there for it, by letter. What nobody has read yet is not among them."""
    wanted = {each.file.sha256 for each in items if each.use == MaterialUse.LOOK}
    if not wanted:
        return {}
    rows = await session.scalars(
        select(LookRow).where(LookRow.file_sha256.in_(wanted), LookRow.reader == READER)
    )
    looks = {row.file_sha256: Look.model_validate(row.look) for row in rows if row.base_sha256}
    return {
        each.letter: looks[each.file.sha256]
        for each in items
        if each.use == MaterialUse.LOOK and each.file.sha256 in looks
    }


def in_its_place(items: Sequence[Item], file_id: str) -> Item | None:
    """The item with this file, or the one that a person handed over instead of it."""
    by_letter = {each.letter: each for each in items}
    found = next((each for each in items if each.row.file_id == file_id), None)
    seen: set[str] = set()
    while found and found.row.replaced_by and found.letter not in seen:
        seen.add(found.letter)
        found = by_letter.get(found.row.replaced_by)
    return found
