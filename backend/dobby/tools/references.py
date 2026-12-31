"""Opening what an agent names by its number: a result, a source, a claim, a report or a file."""

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import StrandRole
from dobby.core.errors import DobbyError
from dobby.deliverables.service import Deliverables
from dobby.sources.library import Slice, Sources
from dobby.sources.material_rows import Item, named
from dobby.sources.quotable import withdrawn
from dobby.store.session import Database
from dobby.store.tables import (
    ClaimRow,
    CommandRow,
    EvidenceRow,
    SourceRow,
    StrandRow,
    ToolCallRow,
)

from .base import ToolContext, ToolFailed, in_one_line, outside
from .delivering import find_deliverable
from .finishing import report_of
from .lists import NAMES, claim_line, instruction_line, listed, may_read
from .workspace import given_items

_RESULT = re.compile(r"\s*\[?r(\d{1,9})\]?\s*", re.IGNORECASE)
_SOURCE = re.compile(r"\s*\[?source\s+(\d{1,6})\]?\s*(?::\s*(.+?)\s*)?", re.IGNORECASE)
CLAIM = re.compile(r"\s*\[?\^?c(\d{1,6})\]?\s*", re.IGNORECASE)
_INSTRUCTION = re.compile(r"\s*i(\d{1,6})\s*", re.IGNORECASE)
_PART = re.compile(r"\s*(\w{1,3})\s*:\s*(\d+)(?:\s*[-–]\s*(\d+))?\s*")  # "B: 40-55"
_WHOLE = 2_000_000  # characters of one source


@dataclass(frozen=True)
class Found:
    ref: str  # as it is written everywhere: "r417", "source 7: Costs"
    what: str
    text: str
    origin: str = ""  # who wrote all of `text`, if it is not marked in it
    source_id: str = ""  # of the source that `text` is a piece of
    start: int = 0  # of that piece

    @property
    def marked(self) -> str:
        return outside(self.origin, self.text) if self.origin else self.text


def result_number(ref: str) -> int | None:
    found = _RESULT.fullmatch(ref)
    return int(found[1]) if found else None


class References:
    def __init__(self, database: Database, sources: Sources, deliverables: Deliverables) -> None:
        self._database = database
        self._sources = sources
        self._deliverables = deliverables

    async def open(self, ctx: ToolContext, ref: str) -> Found:
        """Raises `ToolFailed` with what it could have been."""
        ref = ref.strip()
        if found := _SOURCE.fullmatch(ref):
            return await self._source(ctx, int(found[1]), found[2] or "")
        async with self._database.session() as session:
            if found := await _recorded(session, ctx, ref):
                return found
            items = await given_items(session, ctx)
        if (part := _PART.fullmatch(ref)) and (item := named(items, part[1])):
            return await self._part(ctx, item[0], int(part[2]), int(part[3] or part[2]))
        if item := named(items, ref):
            return await self._material(ctx, *item)
        deliverable = await find_deliverable(self._deliverables, ctx.job_id, ref)
        if deliverable is not None and deliverable.current_version:
            text = await self._deliverables.text(ctx.job_id, deliverable.id)
            name = deliverable.filename
            return Found(name, f"{name}, version {deliverable.current_version}", text)
        raise ToolFailed(
            f"There is nothing called “{in_one_line(ref)}”. Use a number that you were shown, such "
            f"as r417, c12, i3 or source 7, or one of: {', '.join(NAMES)}."
        )

    async def _source(self, ctx: ToolContext, number: int, section: str) -> Found:
        piece = await self._sources.read(
            ctx.job_id, number, section=section, length=_WHOLE, strand_id=ctx.strand_id
        )
        ref = f"source {number}" + (f": {in_one_line(piece.section)}" if section else "")
        return _of_source(ref, piece)

    async def _part(self, ctx: ToolContext, item: Item, first: int, last: int) -> Found:
        """Pages where the file has them, and else lines."""
        number = await self._opened(ctx, item, "")
        wanted = (ctx.job_id, number, first, last)
        try:
            piece = await self._sources.pages(*wanted, strand_id=ctx.strand_id)
        except DobbyError:
            piece = await self._sources.lines(*wanted, strand_id=ctx.strand_id)
        return _of_source(f"{item.letter}: {first}-{last}", piece)

    async def _material(self, ctx: ToolContext, item: Item, member: str) -> Found:
        number = await self._opened(ctx, item, member)
        piece = await self._sources.read(ctx.job_id, number, length=_WHOLE, strand_id=ctx.strand_id)
        ref = f"{item.letter}/{member}" if member else item.letter
        return _of_source(ref, piece)

    async def _opened(self, ctx: ToolContext, item: Item, member: str) -> int:
        async with self._database.session() as session:
            number = await session.scalar(
                select(SourceRow.number)
                .where(
                    SourceRow.job_id == ctx.job_id,
                    SourceRow.file_id == item.file.id,
                    SourceRow.member == member,
                )
                .order_by(SourceRow.number.desc())
                .limit(1)
            )
        if number is None:
            raise ToolFailed(f"You have not read {item.letter} yet. Open it with read_file.")
        return number


def _of_source(ref: str, piece: Slice) -> Found:
    number, title = piece.source.number, in_one_line(piece.source.title)
    what = f"[source {number}] “{title}”"
    return Found(ref, what, piece.text, f"source {number}", piece.source.id, piece.start)


async def _recorded(session: AsyncSession, ctx: ToolContext, ref: str) -> Found | None:
    """What stands in the rows of the job."""
    if (text := await listed(session, ctx, ref.casefold())) is not None:
        return Found(ref.casefold(), ref.casefold(), text)
    if number := result_number(ref):
        call = await session.scalar(
            select(ToolCallRow).where(
                ToolCallRow.job_id == ctx.job_id, ToolCallRow.number == number
            )
        )
        if call is None or not (ctx.role == StrandRole.LEAD or call.strand_id == ctx.strand_id):
            raise ToolFailed(f"There is no result r{number}. Find it by words instead.")
        if why := (await withdrawn(session, ctx.job_id)).get(f"r{number}"):
            raise ToolFailed(f"{why}, so r{number} is not opened again.")
        about = f" “{call.about}”" if call.about else ""
        return Found(f"r{number}", f"{call.tool}{about}", call.result)
    if found := CLAIM.fullmatch(ref):
        return await _claim(session, ctx, int(found[1]))
    if found := _INSTRUCTION.fullmatch(ref):
        command = await session.scalar(
            select(CommandRow).where(
                CommandRow.job_id == ctx.job_id, CommandRow.number == int(found[1])
            )
        )
        if command is None or not may_read(ctx, command):
            raise ToolFailed(f"There is no instruction i{found[1]}.")
        return Found(f"i{command.number}", "an instruction", instruction_line(command))
    assistant = await session.get(StrandRow, ref)
    if assistant is None or assistant.job_id != ctx.job_id or not assistant.result:
        return None
    title = in_one_line(assistant.title)
    return Found(assistant.id, f"the report of {title}", report_of(assistant))


async def _claim(session: AsyncSession, ctx: ToolContext, number: int) -> Found:
    claim = await session.scalar(
        select(ClaimRow).where(ClaimRow.job_id == ctx.job_id, ClaimRow.number == number)
    )
    if claim is None:
        raise ToolFailed(f"There is no claim c{number}.")
    quotes = await session.execute(
        select(SourceRow.number, EvidenceRow.locator, EvidenceRow.quote)
        .join(SourceRow, SourceRow.id == EvidenceRow.source_id)
        .where(EvidenceRow.claim_id == claim.id)
        .order_by(EvidenceRow.id)
    )
    lines = [claim_line(claim), *([f"Worked out: {claim.working}"] if claim.working else [])]
    for source, locator, quote in quotes:
        place = f", {in_one_line(locator)}" if locator else ""
        lines.append(f"From source {source}{place}:\n{outside(f'source {source}', quote)}")
    return Found(f"c{number}", "a claim", "\n".join(lines))
