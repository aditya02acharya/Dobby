"""One worker's turn with one job, from taking it over until it ends, waits or is handed on.

The work is a task that can be cancelled at any await. While it goes on, this watches the inbox, so
that stopping takes effect in the middle of a model call. Nothing is kept in memory between two
steps: after a crash, the next worker reads the same records and does what comes next.
"""

import asyncio
from datetime import datetime

from dobby.contract import JobStatus, Phase
from dobby.jobs.state import move, run_clock
from dobby.store.session import DATABASE_AWAY
from dobby.store.tables import JobRow

from . import inbox, trouble
from .checking import check
from .kit import Hold, Kit
from .lease import Lease, LeaseLost
from .triage import agree, triage
from .work import work

_LOOK_AGAIN = 1.0  # seconds, in case the notice of an instruction got lost


class JobRun:
    def __init__(self, kit: Kit, lease: Lease) -> None:
        self.hold = Hold(kit, lease)
        self.wake = asyncio.Event()  # set when an instruction has arrived
        self.stopping = False  # set to hand the job on after the current step
        self._ends_at: datetime | None = None  # when even a step under way has to end

    async def run(self) -> None:
        """Raises `LeaseLost` when somebody else has the job now."""
        while True:
            steps = asyncio.create_task(self._advance())
            try:
                interrupted = await self._is_interrupted(steps)
            finally:
                steps.cancel()
                await asyncio.gather(steps, return_exceptions=True)
            if not interrupted:
                await steps  # for its exception, if it had one
                return
            if not steps.cancelled() and isinstance(steps.exception(), LeaseLost):
                raise LeaseLost(self.hold.job_id)

    async def _advance(self) -> None:
        """Step after step, for as long as nobody has to be asked."""
        while await inbox.apply(self.hold) and not self.stopping:
            job = await self._begin()
            if job is None:
                return
            try:
                self._ends_at = await self._deadline(job)
                await self.hold.prepare()
                await self._step(job)
                await trouble.recovered(self.hold, job)
            except LeaseLost:
                raise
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

    async def _deadline(self, job: JobRow) -> datetime | None:
        """What exists then is checked and delivered, so that comes before finishing a step."""
        limits = await self.hold.kit.policy.effective(job.id)
        ahead = limits.deadline_at is not None and limits.deadline_at > self.hold.kit.clock.now()
        return limits.deadline_at if ahead and job.phase == Phase.WORK else None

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

    async def _is_interrupted(self, steps: asyncio.Task[None]) -> bool:
        """Waits until the work has come to its own end, or something must take effect at once."""
        while not steps.done():
            notice = asyncio.create_task(self.wake.wait())
            await asyncio.wait(
                {steps, notice}, timeout=_LOOK_AGAIN, return_when=asyncio.FIRST_COMPLETED
            )
            notice.cancel()
            self.wake.clear()
            late = self._ends_at is not None and self._ends_at <= self.hold.kit.clock.now()
            if not steps.done() and (late or await self._must_stop()):
                return True
        return False

    async def _must_stop(self) -> bool:
        """A database that is away for a moment is no reason to throw away an answer that a model
        is still writing. If it stays away, the lease ends, and the work with it."""
        try:
            return await inbox.is_urgent(self.hold)
        except DATABASE_AWAY:
            return False
