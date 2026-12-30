"""One worker's turn with one job, from taking it over until it ends, waits or is handed on.

The work is a task that can be cancelled at any await. While it goes on, this watches the inbox, so
that stopping takes effect in the middle of a model call. Nothing is kept in memory between two
steps: after a crash, the next worker reads the same records and does what comes next.
"""

import asyncio

from dobby.contract import CommandKind, JobStatus, Phase, StrandRole
from dobby.jobs.state import move, run_clock
from dobby.store.tables import JobRow, StrandRow, StrandStatus

from . import inbox, trouble
from .agents import open_strands
from .calls import abandon
from .checking import check
from .kit import Hold, Kit
from .lease import Lease, LeaseLost
from .log import open_calls
from .triage import agree, triage
from .work import work

_LOOK_AGAIN = 1.0  # seconds, in case the notice of an instruction got lost
_SET_ASIDE = (CommandKind.STEER, CommandKind.REVISE, CommandKind.FINISH)
_NEWER_WORD = "Stopped before it had ended, because the person gave a new instruction."


class JobRun:
    def __init__(self, kit: Kit, lease: Lease) -> None:
        self.hold = Hold(kit, lease)
        self.wake = asyncio.Event()  # set when an instruction has arrived
        self.stopping = False  # set to hand the job on after the current step

    async def run(self) -> None:
        """Raises `LeaseLost` when somebody else has the job now."""
        await self._take_over()
        while True:
            step = asyncio.create_task(self._advance())
            try:
                interrupted_by = await self._until_interrupted(step)
            finally:
                step.cancel()
                await asyncio.gather(step, return_exceptions=True)
            if interrupted_by is None:
                await step  # for its exception, if it had one
                return
            if not step.cancelled() and isinstance(step.exception(), LeaseLost):
                raise LeaseLost(self.hold.job_id)
            await self._set_aside(interrupted_by)

    async def _take_over(self) -> None:
        """Bring to an end what a worker that stopped has left behind."""
        kit = self.hold.kit
        await kit.prompts.refresh()
        await kit.budget.recover(self.hold.job_id)
        await kit.actions.reconcile(self.hold.job_id)
        if waiting := await inbox.urgent(self.hold):
            await self._set_aside(waiting)

    async def _advance(self) -> None:
        """Step after step, for as long as nobody has to be asked."""
        while await inbox.apply(self.hold) and not self.stopping:
            job = await self._begin()
            if job is None:
                return
            try:
                await self._step(job)
                await trouble.recovered(self.hold, job)
            except LeaseLost:
                raise
            except ExceptionGroup as group:
                await trouble.handle(self.hold, group.exceptions[0])
            except Exception as error:  # noqa: BLE001 - every error has a meaning for the job
                await trouble.handle(self.hold, error)
            if (await self.hold.read()).status != JobStatus.RUNNING:
                return

    async def _begin(self) -> JobRow | None:
        """The job, running. None when it has ended."""
        async with self.hold.write() as (session, job):
            if job.phase == Phase.DONE:
                return None
            now = self.hold.kit.clock.now()
            if job.status != JobStatus.RUNNING:
                await move(session, self.hold.kit.events, job, JobStatus.RUNNING, at=now)
            elif job.clock != "working":
                run_clock(job, "working", now)
        return job

    async def _step(self, job: JobRow) -> None:
        match job.phase:
            case Phase.TRIAGE:
                await triage(self.hold, job)
            case Phase.BRIEF:
                await agree(self.hold)
            case Phase.WORK:
                await work(self.hold)
            case Phase.CHECK:
                await check(self.hold, job)
            case Phase.DONE:
                pass

    async def _until_interrupted(self, step: asyncio.Task[None]) -> CommandKind | None:
        """What must take effect at once, or None when the work has come to its own end."""
        while not step.done():
            notice = asyncio.create_task(self.wake.wait())
            await asyncio.wait(
                {step, notice}, timeout=_LOOK_AGAIN, return_when=asyncio.FIRST_COMPLETED
            )
            notice.cancel()
            self.wake.clear()
            if not step.done() and (kind := await inbox.urgent(self.hold)):
                return kind
        return None

    async def _set_aside(self, kind: CommandKind) -> None:
        """A new instruction overtakes the step under way. A pause does not: it goes on later."""
        if kind not in _SET_ASIDE:
            return
        for strand in await open_strands(self.hold):
            if strand.role == StrandRole.LEAD:
                async with self.hold.kit.database.session() as session:
                    calls = await open_calls(session, strand.id)
                await abandon(self.hold, strand, calls, _NEWER_WORD)
            else:
                await self._stop(strand)

    async def _stop(self, assistant: StrandRow) -> None:
        async with self.hold.write() as (session, _):
            strand = await session.get_one(StrandRow, assistant.id)
            strand.status = StrandStatus.STOPPED
            strand.finished_at = self.hold.kit.clock.now()
