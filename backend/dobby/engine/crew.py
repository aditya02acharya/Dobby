"""The assistants of one job while this worker holds it.

Each is a task that outlives a step of the lead. The tasks are only here to save time: what they
are doing is all in rows, so the next worker starts every assistant that was at work again.
"""

import asyncio
from collections.abc import Collection, Coroutine
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import CommandKind
from dobby.store.tables import CommandRow, JobRow, StrandRow, StrandStatus
from dobby.tools.base import in_one_line
from dobby.tools.finishing import CrewNews, report_of

from . import assistant
from .assistant import CutOff
from .handover import end_assistant, not_given
from .kit import Hold
from .routing import AT_WORK, assistants_at_work
from .view import beginning

_SHARE = 0.2  # of the window, for all reports that are given at once
_GO_ON = (
    "They go on with their work, and you get each report when it is there. Do not start them again."
)


class Crew:
    """`assistant.Company` for one run of a job."""

    def __init__(self, hold: Hold) -> None:
        self._hold = hold
        self._tasks: dict[str, asyncio.Task[None]] = {}  # by assistant
        self._leaving: set[asyncio.Task[None]] = set()  # done with their assistant
        self._asking: dict[str, asyncio.Task[Any]] = {}
        self._cut: set[str] = set()
        self._changed = asyncio.Event()
        self._woken = False
        self._failure: Exception | None = None
        self._resting = False

    @property
    def resting(self) -> bool:
        return self._resting

    # --- Starting and ending ----------------------------------------------------------------

    async def start(self) -> None:
        """A task for every assistant at work that has none, as far as there is room."""
        self._resting = False
        async with self._hold.kit.database.session() as session:
            if not await assistants_at_work(session, self._hold.job_id):
                return
        settings = await self._hold.kit.preferences.get()
        async with self._hold.write() as (session, job):
            at_work = await assistants_at_work(session, job.id)
            running = [each for each in at_work if each.status == StrandStatus.RUNNING]
            room = max(1, settings.max_assistants) - len(running)
            for each in at_work:
                if each.status == StrandStatus.WAITING and room > 0:
                    each.status = StrandStatus.RUNNING
                    running.append(each)
                    room -= 1
        for each in running:
            if each.id not in self._tasks:
                self._tasks[each.id] = asyncio.create_task(self._run(each))

    async def _run(self, strand: StrandRow) -> None:
        try:
            has_ended = await assistant.run(self._hold, self, strand)
            self._leave(strand.id)
            if has_ended and not self._resting:
                await self.start()  # there is room for one that waited
        except Exception as error:  # noqa: BLE001 - `check` raises it where the job can act on it
            self._failure = self._failure or error
            self._resting = True
        finally:
            self._leave(strand.id)
            self._changed.set()

    def _leave(self, strand_id: str) -> None:
        """From here on somebody may set the same assistant to work again."""
        task = asyncio.current_task()
        if task is not None and self._tasks.get(strand_id) is task:
            del self._tasks[strand_id]
            self._leaving.add(task)
            task.add_done_callback(self._leaving.discard)

    async def stop(self, strand_ids: Collection[str], why: str, *, by: str = "engine") -> None:
        """They hand over what they have, and are not at work any more."""
        await self._cancel([self._tasks[each] for each in strand_ids if each in self._tasks])
        async with self._hold.write() as (session, _):
            now = self._hold.kit.clock.now()
            for strand_id in strand_ids:
                row = await session.get_one(StrandRow, strand_id)
                if row.status in AT_WORK:
                    events = self._hold.kit.events
                    await end_assistant(
                        session, events, row, StrandStatus.STOPPED, at=now, why=why, actor=by
                    )

    async def rest(self) -> None:
        """Nobody starts anything new, and what is under way may end."""
        self._resting = True
        await asyncio.gather(*self._everybody(), return_exceptions=True)

    async def close(self) -> None:
        """At once. Whoever was at work still is, for the next worker or after a pause."""
        self._resting = True
        await self._cancel(self._everybody())

    async def look(self) -> None:
        """Let go of those that a person has stopped from the page."""
        known = dict(self._tasks)  # whoever is engaged while we look is none of these
        if not known:
            return
        async with self._hold.kit.database.session() as session:
            at_work = {each.id for each in await assistants_at_work(session, self._hold.job_id)}
        await self._cancel([task for key, task in known.items() if key not in at_work])

    def _everybody(self) -> list[asyncio.Task[None]]:
        return [*self._tasks.values(), *self._leaving]

    async def _cancel(self, tasks: Collection[asyncio.Task[None]]) -> None:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    # --- Asking, and cutting an answer off --------------------------------------------------

    async def ask[T](self, strand_id: str, question: Coroutine[Any, Any, T]) -> T:
        if strand_id in self._cut:  # said since it last looked
            self._cut.discard(strand_id)
            question.close()
            raise CutOff
        task = self._asking[strand_id] = asyncio.create_task(question)
        try:
            return await task
        except asyncio.CancelledError:
            me = asyncio.current_task()
            if strand_id in self._cut and not (me and me.cancelling()):
                raise CutOff from None
            raise
        finally:
            self._cut.discard(strand_id)
            del self._asking[strand_id]

    def cut(self, strand_ids: Collection[str]) -> None:
        """End these model calls and nothing else."""
        for strand_id in strand_ids:
            if strand_id in self._tasks:
                self._cut.add(strand_id)
            if task := self._asking.get(strand_id):
                task.cancel()

    # --- What the lead hears ----------------------------------------------------------------

    async def is_busy(self) -> bool:
        async with self._hold.kit.database.session() as session:
            return bool(await assistants_at_work(session, self._hold.job_id))

    def wake(self) -> None:
        """The lead has something to hear that cannot wait for the reports."""
        self._woken = True
        self._changed.set()

    def listen(self) -> None:
        """The lead is about to hear everything that was said up to now."""
        self._woken = False

    def check(self) -> None:
        """Raise what stops the whole job, if one of them met it."""
        if self._failure is not None:
            raise self._failure

    async def wait(self) -> None:
        """Until all have reported, one has failed, or somebody woke the lead."""
        while True:
            self._changed.clear()
            self.check()
            if self._woken:
                return
            await self.start()  # also in the place of one that a person stopped
            async with self._hold.write() as (session, job):
                at_work = await assistants_at_work(session, job.id)
                ended = await not_given(session, job.id, job.round)
            if not at_work or any(each.status == StrandStatus.FAILED for each in ended):
                return
            await self._changed.wait()

    async def news(self, session: AsyncSession, job: JobRow, window: int) -> CrewNews:
        """Reports that the lead does not have yet, and who is still at work. Each gets its part of
        the room, so that a long one does not push out the others."""
        ended = await not_given(session, job.id, job.round)
        most = int(window * _SHARE) // max(1, len(ended))
        parts = [f"## {each.title}\n{await _report(session, each, most)}" for each in ended]
        at_work = await assistants_at_work(session, job.id)
        if at_work:
            parts.append("\n".join(["Still at work:", *map(_state, at_work), _GO_ON]))
        elif not parts:
            parts.append("No assistant is at work, and you have every report.")
        return CrewNews("\n\n".join(parts), [each.id for each in ended])


async def _report(session: AsyncSession, strand: StrandRow, tokens: int) -> str:
    """What it found, and before it what people said to it alone."""
    words = await session.scalars(
        select(CommandRow)
        .where(
            CommandRow.strand_id == strand.id,
            CommandRow.kind == CommandKind.STEER,
            CommandRow.seen_at_step.is_not(None),
            CommandRow.withdrawn_at.is_(None),
        )
        .order_by(CommandRow.number)
    )
    said = [f"{each.by} said to it while it worked: “{each.text}”" for each in words]
    return "\n".join([*said, beginning(report_of(strand), tokens, strand.id)])


def _state(strand: StrandRow) -> str:
    title = in_one_line(strand.title)
    if strand.status == StrandStatus.WAITING:
        return f"- {title}: starts when there is room"
    doing = f", {in_one_line(strand.activity)}" if strand.activity else ""
    return f"- {title}: step {strand.steps}{doing}"
