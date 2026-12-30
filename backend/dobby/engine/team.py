"""`tools.finishing.AssistantTeam` for one job: what the lead's tools about assistants do."""

from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import StrandRole
from dobby.sources.material_rows import items_of
from dobby.sources.opened import Slice
from dobby.store.tables import (
    ClaimRow,
    ClauseRow,
    EventRow,
    FactRow,
    JobRow,
    SourceRow,
    StrandRow,
    StrandStatus,
)
from dobby.tools.base import ToolContext, ToolFailed
from dobby.tools.finishing import Assignment, CrewNews

from .assignments import Known, letters, source_named, unknown, written
from .assistant import MORE_STEPS, last_step
from .calls import abandon
from .crew import Crew
from .kit import Hold
from .routing import AT_WORK, tell_newcomer
from .words import send_word

_LONGEST_PASSAGE = 20_000  # characters, which is more than an assignment ever shows
_STOPPED = "You stopped it."


class Team:
    def __init__(self, hold: Hold, crew: Crew) -> None:
        self._hold = hold
        self._crew = crew

    async def work_on(self, ctx: ToolContext, assignments: list[Assignment]) -> CrewNews:
        """An assistant's id follows from the call that started it. When that call is run again
        after a crash, they are there already and only have to be waited for."""
        async with self._hold.kit.database.session() as session:
            begun = await session.get(StrandRow, _id(ctx, 0)) is not None
        if not begun:
            await self._engage(ctx, assignments)
        return await self.wait()

    async def wait(self) -> CrewNews:
        await self._crew.start()
        await self._crew.wait()
        return await self._news()

    async def tell(self, ctx: ToolContext, names: list[str], text: str) -> str:
        """One that has ended is set to work again, with its conversation as it was."""
        told, again = [], []
        async with self._hold.write() as (session, job):
            for strand in _named(await self._all(session, job), names):
                if await _was_told_in(session, strand, ctx.call_id):
                    continue  # the call is run again after a crash
                if strand.status not in AT_WORK:
                    await self._set_to_work(session, job, strand)
                    again.append(strand.title)
                word = {
                    "text": text,
                    "call_id": ctx.call_id,
                    # Or one at its last step could not do anything about it.
                    "last_step": max(strand.steps + MORE_STEPS, await last_step(session, strand)),
                }
                await send_word(session, self._hold.kit.events, strand, sender="lead", **word)
                told.append(strand.title)
        await self._crew.start()
        lines = [f"Told: {', '.join(told)}." if told else "They know already."]
        if again:
            lines.append(f"At work again: {', '.join(again)}.")
        return " ".join(lines)

    async def stop(self, names: list[str]) -> CrewNews:
        async with self._hold.write() as (session, job):
            strands = _named(await self._all(session, job), names)
        await self._crew.stop([each.id for each in strands], _STOPPED)
        await self._crew.start()
        return await self._news()

    async def _news(self) -> CrewNews:
        window = await self._hold.window()
        async with self._hold.write() as (session, job):
            return await self._crew.news(session, job, window)

    async def _all(self, session: AsyncSession, job: JobRow) -> Sequence[StrandRow]:
        rows = await session.scalars(
            select(StrandRow)
            .where(
                StrandRow.job_id == job.id,
                StrandRow.role == StrandRole.ASSISTANT,
                StrandRow.round == job.round,
            )
            .order_by(StrandRow.created_at, StrandRow.id)
        )
        return rows.all()

    async def _set_to_work(self, session: AsyncSession, job: JobRow, strand: StrandRow) -> None:
        now = self._hold.kit.clock.now()
        await abandon(session, strand, "Stopped before it had ended.", step=job.step, at=now)
        strand.status, strand.result = StrandStatus.WAITING, ""
        strand.finished_at = strand.given_at_step = None
        await self._note_start(session, strand)

    async def _note_start(self, session: AsyncSession, strand: StrandRow) -> None:
        data = {"strand_id": strand.id, "role": strand.role, "title": strand.title}
        await self._hold.kit.events.append(session, strand.job_id, "strand.started", data)

    async def _engage(self, ctx: ToolContext, wanted: Sequence[Assignment]) -> None:
        """All of them or none: what an assignment names has to be there."""
        known = await self._known(ctx.job_id)
        problems = [
            f"- {each.title}: there is no {', no '.join(wrong)}."
            for each in wanted
            if (wrong := unknown(each, known))
        ]
        if problems:
            raise ToolFailed("\n".join(["Nobody was started. Correct this first:", *problems]))
        passages = [await self._passages(ctx.job_id, each) for each in wanted]
        window = await self._hold.window()
        async with self._hold.write() as (session, job):
            titles = _free_titles(wanted, [each.title for each in await self._all(session, job)])
            for index, each in enumerate(wanted):
                strand = StrandRow(
                    id=_id(ctx, index),
                    job_id=job.id,
                    role=StrandRole.ASSISTANT,
                    title=titles[index],
                    assignment=written(
                        each,
                        known,
                        passages=passages[index],
                        others=[title for title in titles if title != titles[index]],
                        window=window,
                    ),
                    model=job.model,
                    status=StrandStatus.WAITING,
                    round=job.round,
                    lines=each.lines,
                    sources=each.sources,
                    facts=each.facts,
                    materials=letters(each, known),
                    created_at=self._hold.kit.clock.now(),
                )
                session.add(strand)
                await session.flush()
                await self._note_start(session, strand)
                await tell_newcomer(session, self._hold.kit.events, job, strand)

    async def _known(self, job_id: str) -> Known:
        async with self._hold.kit.database.session() as session:

            async def rows[T](table: type[T], order: object) -> Sequence[T]:
                query = select(table).where(table.job_id == job_id).order_by(order)  # ty: ignore
                return (await session.scalars(query)).all()

            sources = await rows(SourceRow, SourceRow.number)
            return Known(
                clauses=await rows(ClauseRow, ClauseRow.number),
                sources={row.number: row.title for row in sources},
                claims=await rows(ClaimRow, ClaimRow.number),
                facts=await rows(FactRow, FactRow.key),
                items=await items_of(session, job_id),
            )

    async def _passages(self, job_id: str, assignment: Assignment) -> list[Slice]:
        """Of sources named with a section. The words for a section that is not there come from
        the library, and name those that are."""
        named = [source for each in assignment.sources if (source := source_named(each))]
        return [
            await self._hold.kit.sources.read(
                job_id, number, section=section, length=_LONGEST_PASSAGE
            )
            for number, section in named
            if section
        ]


def _id(ctx: ToolContext, index: int) -> str:
    return f"{ctx.record_id('str')}{index}"


def _free_titles(wanted: Sequence[Assignment], taken: Sequence[str]) -> list[str]:
    """Their titles are how the lead names them, so no two may be the same."""
    used = {title.casefold() for title in taken}
    titles = []
    for each in wanted:
        title, number = each.title, 2
        while title.casefold() in used:
            title, number = f"{each.title} ({number})", number + 1
        used.add(title.casefold())
        titles.append(title)
    return titles


def _named(strands: Sequence[StrandRow], names: Sequence[str]) -> list[StrandRow]:
    """By title, or by a part of it that only one has."""
    found: dict[str, StrandRow] = {}
    for name in names:
        wanted = name.strip().casefold()
        same = [each for each in strands if each.title.casefold() == wanted]
        like = same or [each for each in strands if wanted and wanted in each.title.casefold()]
        if len(like) != 1:
            known = ", ".join(f"“{each.title}”" for each in strands) or "none in this round"
            raise ToolFailed(f"No one assistant is called “{name}”. There are: {known}.")
        found[like[0].id] = like[0]
    return list(found.values())


async def _was_told_in(session: AsyncSession, strand: StrandRow, call_id: str) -> bool:
    query = select(EventRow.seq).where(
        EventRow.job_id == strand.job_id,
        EventRow.type == "strand.told",
        EventRow.data["strand_id"].astext == strand.id,
        EventRow.data["call_id"].astext == call_id,
    )
    return await session.scalar(query.limit(1)) is not None
