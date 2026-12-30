"""Assistants: agents that each do one reading assignment for the lead, side by side.

They use the job's money and limits, have their own conversation, and cannot write deliverables,
talk to people or start others. An assistant's id follows from the call that started it, so when
that call is run again after a crash, each one continues where it was.
"""

import asyncio
import logging

from dobby.contract import SpendPurpose, StrandRole
from dobby.core.errors import DobbyError
from dobby.gateway.types import Finish, ModelTurn
from dobby.jobs.state import elapsed
from dobby.store.session import DATABASE_AWAY
from dobby.store.tables import StrandRow, StrandStatus, ToolCallState
from dobby.tools.base import ToolContext
from dobby.tools.finishing import Assignment, CrewNews, Submit

from .calls import run_calls
from .forecast import time_left
from .kit import DatabaseGone, Hold, Suspended
from .lease import LeaseLost
from .log import open_calls
from .silence import LEAST_TEXT, MOST_SILENT, remind, silent_turns
from .trouble import stops_the_job
from .turn import Equipped, ask, equip

log = logging.getLogger(__name__)

_MOST_STEPS = 24
_CLOSING_STEPS = 3  # before the last one, the assistant is told to report


class Team:
    """`tools.finishing.AssistantTeam` for one job."""

    def __init__(self, hold: Hold) -> None:
        self._hold = hold

    async def work_on(self, ctx: ToolContext, assignments: list[Assignment]) -> CrewNews:
        settings = await self._hold.kit.preferences.get()
        room = asyncio.Semaphore(max(1, settings.max_assistants))
        strands = [f"{ctx.record_id('str')}{index}" for index in range(len(assignments))]
        reports = [""] * len(assignments)

        async def one(index: int, assignment: Assignment) -> None:
            async with room:
                strand = await self._strand(strands[index], assignment)
                reports[index] = await self._report(strand)

        try:
            async with asyncio.TaskGroup() as tasks:
                for index, assignment in enumerate(assignments):
                    tasks.create_task(one(index, assignment))
        except ExceptionGroup as group:
            raise group.exceptions[0] from group
        parts = [
            f"## {assignment.title}\n{report}"
            for assignment, report in zip(assignments, reports, strict=True)
        ]
        return CrewNews("\n\n".join(parts), strands)

    async def _strand(self, strand_id: str, assignment: Assignment) -> StrandRow:
        async with self._hold.write() as (session, job):
            strand = await session.get(StrandRow, strand_id)
            if strand is None:
                strand = StrandRow(
                    id=strand_id,
                    job_id=job.id,
                    role=StrandRole.ASSISTANT,
                    title=assignment.title,
                    assignment=_written(assignment),
                    model=job.model,
                    round=job.round,
                    lines=assignment.lines,
                    sources=assignment.sources,
                    facts=assignment.facts,
                    created_at=self._hold.kit.clock.now(),
                )
                session.add(strand)
                data = {"strand_id": strand.id, "role": strand.role, "title": strand.title}
                await self._hold.kit.events.append(session, job.id, "strand.started", data)
            strand.model = job.model  # a person may have chosen another one since
        return strand

    async def _report(self, strand: StrandRow) -> str:
        """What the assistant found. One that fails says so and does not stop the others."""
        if strand.status in (StrandStatus.DONE, StrandStatus.FAILED):
            return strand.result
        try:
            result, status = await self._work(strand), StrandStatus.DONE
        except LeaseLost, Suspended:
            raise
        except DATABASE_AWAY as error:
            raise Suspended(DatabaseGone()) from error
        except Exception as error:
            if isinstance(error, DobbyError) and stops_the_job(error):
                raise Suspended(error) from error
            log.warning("An assistant stopped early", exc_info=error)
            why = error.message if isinstance(error, DobbyError) else "Something went wrong."
            result = (
                f"This assistant stopped before it could report: {why} "
                "What it recorded with cite before that still counts."
            )
            status = StrandStatus.FAILED
        async with self._hold.write() as (session, job):
            row = await session.get_one(StrandRow, strand.id)
            row.status, row.result, row.activity = status, result, ""
            row.finished_at = self._hold.kit.clock.now()
            data = {"strand_id": row.id, "title": row.title, "status": status}
            await self._hold.kit.events.append(session, job.id, "strand.finished", data)
        return result

    async def _work(self, strand: StrandRow) -> str:
        text = ""
        for number in range(strand.steps + 1, _MOST_STEPS + 1):
            job = await self._hold.read()
            agent = await equip(self._hold, job, strand, "assistant")
            async with self._hold.write() as (session, _):
                calls = await open_calls(session, strand.id)
                row = await session.get_one(StrandRow, strand.id)
                row.steps = number
                if not calls and number == _MOST_STEPS - _CLOSING_STEPS:
                    await remind(self._hold, session, strand, "wrap_up", step=job.step)
            if not calls:
                if self._time_is_up(agent):
                    return text or "The time was used up before this assistant could report."
                answered = await ask(self._hold, agent, SpendPurpose.DELEGATED)
                calls = answered.calls
                text = answered.said.text
                if not calls:
                    if await self._has_reported(strand, answered.said):
                        return text or "This assistant found nothing to report."
                    continue
            for call in await run_calls(self._hold, agent.turn, calls):
                if call.tool == Submit.name and call.state == ToolCallState.DONE:
                    return str(call.data.get("report") or text or "It reported nothing.")
        return text or "This assistant used all of its steps and did not report."

    def _time_is_up(self, agent: Equipped) -> bool:
        now = self._hold.kit.clock.now()
        worked, _ = elapsed(agent.job, now)
        return time_left(agent.turn.ctx.limits, worked, now).over

    async def _has_reported(self, strand: StrandRow, said: ModelTurn) -> bool:
        """It called no tool. That may be its report, or only what it is about to do."""
        cut_off = said.finish == Finish.LENGTH
        async with self._hold.write() as (session, job):
            silent = await silent_turns(session, strand.id)
            if silent >= MOST_SILENT or (len(said.text) >= LEAST_TEXT and not cut_off):
                return True
            prompt = "cut_off" if cut_off else "nudge"
            await remind(self._hold, session, strand, prompt, step=job.step)
        return False


def _written(assignment: Assignment) -> str:
    """The assistant has the brief, the sources and the claims itself, so numbers are enough."""
    named = (
        ("Report", assignment.report),
        ("Lines of the brief it is about", ", ".join(map(str, assignment.lines))),
        ("Sources to use", ", ".join(assignment.sources)),
        ("Facts to use", ", ".join(assignment.facts)),
    )
    return "\n".join([assignment.task, *(f"{what}: {which}" for what, which in named if which)])
