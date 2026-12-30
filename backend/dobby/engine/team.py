"""Assistants: agents that each do one reading assignment for the lead, side by side.

They use the job's money and limits, have their own conversation, and cannot write deliverables,
talk to people or start others. An assistant's id follows from the call that started it, so when
that call is run again after a crash, each one continues where it was.
"""

import asyncio
import logging
from collections.abc import Sequence

from dobby.contract import SpendPurpose, StrandRole
from dobby.core.errors import DobbyError
from dobby.store.tables import StrandRow, StrandStatus, ToolCallState
from dobby.tools.base import ToolContext
from dobby.tools.finishing import Assignment, Submit

from .calls import run_calls
from .kit import Hold
from .log import open_calls, tell
from .trouble import Suspended, stops_the_job
from .turn import ask, equip

log = logging.getLogger(__name__)

_MOST_STEPS = 24
_CLOSING_STEPS = 3  # before the last one, the assistant is told to report


class Team:
    """`tools.finishing.AssistantTeam` for one job."""

    def __init__(self, hold: Hold) -> None:
        self._hold = hold

    async def work_on(self, ctx: ToolContext, assignments: Sequence[Assignment]) -> list[str]:
        settings = await self._hold.kit.preferences.get()
        room = asyncio.Semaphore(max(1, settings.max_assistants))
        reports = [""] * len(assignments)

        async def one(index: int, assignment: Assignment) -> None:
            async with room:
                strand = await self._strand(f"{ctx.record_id('str')}{index}", assignment)
                reports[index] = await self._report(strand)

        try:
            async with asyncio.TaskGroup() as tasks:
                for index, assignment in enumerate(assignments):
                    tasks.create_task(one(index, assignment))
        except ExceptionGroup as group:
            raise group.exceptions[0] from group
        return reports

    async def _strand(self, strand_id: str, assignment: Assignment) -> StrandRow:
        async with self._hold.write() as (session, job):
            strand = await session.get(StrandRow, strand_id)
            if strand is None:
                strand = StrandRow(
                    id=strand_id,
                    job_id=job.id,
                    role=StrandRole.ASSISTANT,
                    title=assignment.title,
                    assignment=assignment.task,
                    model=job.model,
                    created_at=self._hold.kit.clock.now(),
                )
                session.add(strand)
                data = {"strand_id": strand.id, "role": strand.role, "title": strand.title}
                await self._hold.kit.events.append(session, job.id, "strand.started", data)
        return strand

    async def _report(self, strand: StrandRow) -> str:
        """What the assistant found. One that fails says so and does not stop the others."""
        if strand.status in (StrandStatus.DONE, StrandStatus.FAILED):
            return strand.result
        try:
            result, status = await self._work(strand), StrandStatus.DONE
        except DobbyError as error:
            if stops_the_job(error):
                raise Suspended(error) from error
            log.warning("An assistant stopped early: %s", error.message)
            result = (
                f"This assistant stopped before it could report: {error.message} "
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
                    now = self._hold.kit.clock.now()
                    closing = self._hold.kit.prompts.render("wrap_up", model=strand.model)
                    await tell(session, strand, closing.text, step=job.step, at=now)
            if not calls:
                answered = await ask(self._hold, agent, SpendPurpose.DELEGATED)
                calls = answered.calls
                text = answered.said.text
                if not calls:
                    return text or "This assistant found nothing to report."
            for call in await run_calls(self._hold, agent.turn, calls):
                if call.tool == Submit.name and call.state == ToolCallState.DONE:
                    return str(call.data.get("report") or text or "It reported nothing.")
        return text or "This assistant used all of its steps and did not report."
