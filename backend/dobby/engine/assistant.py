"""One assistant at work: an agent that does a reading assignment for the lead.

It uses the job's money and limits, has its own conversation, and cannot write deliverables, talk
to people or start others. Between two steps it reads what people and the lead have said to it.
"""

import logging
from collections.abc import Coroutine
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import SpendPurpose
from dobby.core.errors import DobbyError
from dobby.gateway.types import Finish, ModelTurn
from dobby.store.job_state import worked_in_round
from dobby.store.session import DATABASE_AWAY
from dobby.store.tables import EventRow, StrandRow, StrandStatus, ToolCallRow, ToolCallState
from dobby.tools.finishing import Submit

from .calls import Room, run_calls
from .equipment import Equipped, equip
from .forecast import time_left
from .handover import end_assistant
from .kit import DatabaseGone, Hold, Suspended, stops_the_job
from .lease import LeaseLost
from .log import open_calls
from .silence import LEAST_TEXT, MOST_SILENT, remind, silent_turns
from .turn import ask, room_for_steps
from .words import note_read, read_words, unread

log = logging.getLogger(__name__)

MOST_STEPS = 24
MORE_STEPS = 12  # at least, for one that the lead tells something
_CLOSING_STEPS = 3  # before the last one, the assistant is told to report


class CutOff(Exception):
    """A person said "now", so the answer under way is not wanted any more."""


class Company(Protocol):
    """The crew, as far as one of them needs it."""

    @property
    def resting(self) -> bool:
        """Nobody starts anything new."""
        ...

    async def ask[T](self, strand_id: str, question: Coroutine[Any, Any, T]) -> T:
        """Raises `CutOff`."""
        ...

    def wake(self) -> None: ...


async def run(hold: Hold, company: Company, strand: StrandRow) -> bool:
    """True when it has ended, and False when it has to rest and stays as it is. Its own faults end
    only itself; what stops the whole job is raised."""
    try:
        return await _work(hold, company, strand)
    except LeaseLost, Suspended:
        raise
    except DATABASE_AWAY as error:
        raise Suspended(DatabaseGone()) from error
    except Exception as error:
        if isinstance(error, DobbyError) and stops_the_job(error):
            raise Suspended(error) from error
        log.warning("An assistant stopped early", exc_info=error)
        why = error.message if isinstance(error, DobbyError) else "Something went wrong."
        return await _end(hold, strand.id, StrandStatus.FAILED, why=why)


async def _work(hold: Hold, company: Company, strand: StrandRow) -> bool:
    room: Room | None = None  # known once it was asked
    while not company.resting:
        settings = await hold.kit.preferences.get()
        async with hold.write() as (session, job):
            row = await session.get_one(StrandRow, strand.id)
            if row.status != StrandStatus.RUNNING:
                return True  # somebody stopped it
            row.model = job.model  # a person may have chosen another one since
            last = await last_step(session, row)
            calls = await open_calls(session, row.id)
            if not calls:
                await read_words(session, row, settings, step=job.step, now=hold.kit.clock.now())
                if row.steps == last - _CLOSING_STEPS:
                    await remind(hold, session, row, "wrap_up", step=job.step)
        if not calls and row.steps >= last:
            return await _end(hold, row.id, StrandStatus.DONE, why="It had used all of its steps.")
        agent = await equip(hold, job, row, "assistant")
        if calls:
            if await _carry_out(hold, agent, calls, room):
                return True
            continue
        if _time_is_up(hold, agent):
            company.wake()  # the lead decides, or a person allows more, and then it goes on
            return False
        try:
            answered = await company.ask(row.id, ask(hold, agent, SpendPurpose.DELEGATED))
        except CutOff:
            continue
        room = answered.room
        async with hold.write() as (session, _):
            row = await session.get_one(StrandRow, strand.id)
            row.steps += 1
            await note_read(session, hold.kit.events, row, step=row.steps)
        if not answered.calls and await _has_reported(hold, row, answered.said):
            text = answered.said.text
            report = text if len(text) >= LEAST_TEXT else ""  # a remark, and code reports for it
            if await _end(hold, row.id, StrandStatus.DONE, report=report, unless_told=True):
                return True
    return False


async def _carry_out(
    hold: Hold, agent: Equipped, calls: list[ToolCallRow], room: Room | None
) -> bool:
    """True when it has reported with one of them, and there is nothing left for it to read."""
    if room is None:
        room = await room_for_steps(hold, agent)
    for call in await run_calls(hold, agent.turn, calls, room):
        if call.tool == Submit.name and call.state == ToolCallState.DONE:
            report = str(call.data.get("report") or "")
            done = StrandStatus.DONE
            return await _end(hold, agent.strand.id, done, report=report, unless_told=True)
    return False


async def _end(
    hold: Hold,
    strand_id: str,
    status: StrandStatus,
    *,
    report: str = "",
    why: str = "",
    unless_told: bool = False,
) -> bool:
    """`unless_told`: False when somebody said something that it has not read. It goes on then, so
    that no word is lost between the last look and the end."""
    async with hold.write() as (session, _):
        row = await session.get_one(StrandRow, strand_id)
        if row.status != StrandStatus.RUNNING:
            return True
        if unless_told and await unread(session, row) and row.steps < await last_step(session, row):
            return False
        now = hold.kit.clock.now()
        await end_assistant(session, hold.kit.events, row, status, at=now, report=report, why=why)
    return True


async def last_step(session: AsyncSession, strand: StrandRow) -> int:
    """How many steps it has in all. The lead gives it some more with what it tells it."""
    given = await session.scalar(
        select(EventRow.data["last_step"].astext)
        .where(
            EventRow.job_id == strand.job_id,
            EventRow.type == "strand.told",
            EventRow.data["strand_id"].astext == strand.id,
            EventRow.data["last_step"].astext.is_not(None),
        )
        .order_by(EventRow.seq.desc())
        .limit(1)
    )
    return int(given) if given else MOST_STEPS


def _time_is_up(hold: Hold, agent: Equipped) -> bool:
    now = hold.kit.clock.now()
    return time_left(agent.turn.ctx.limits, worked_in_round(agent.job, now), now).over


async def _has_reported(hold: Hold, strand: StrandRow, said: ModelTurn) -> bool:
    """It called no tool. That may be its report, or only what it is about to do."""
    cut_off = said.finish == Finish.LENGTH
    async with hold.write() as (session, job):
        silent = await silent_turns(session, strand.id)
        if silent >= MOST_SILENT or (len(said.text) >= LEAST_TEXT and not cut_off):
            return True
        await remind(hold, session, strand, "cut_off" if cut_off else "nudge", step=job.step)
    return False
