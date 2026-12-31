"""One worker's turn with one job, from taking it over until it ends, waits or is handed on.

The work is a task that can be cancelled at any await. While it goes on, this watches the inbox, so
that stopping takes effect in the middle of a model call, and passes on what people say to the
assistants, which are tasks of their own beside it. Nothing that counts is kept in memory between
two steps: after a crash, the next worker reads the same records and does what comes next.
"""

import asyncio
from datetime import datetime

from dobby.contract import JobStatus, Phase
from dobby.store.job_state import move, run_clock
from dobby.store.session import DATABASE_AWAY
from dobby.store.tables import JobRow

from . import closing, inbox, trouble
from .amending import Amender
from .checking import check
from .crew import Crew
from .ending import deadline_of_work
from .kit import Hold, Kit
from .lease import Lease, LeaseLost
from .triage import agree, triage
from .work import work

_LOOK_AGAIN = 1.0  # seconds, in case the notice of an instruction got lost


class JobRun:
    def __init__(self, kit: Kit, lease: Lease) -> None:
        self.hold = Hold(kit, lease)
        self._crew = Crew(self.hold)
        self._amender = Amender(self.hold)
        self.wake = asyncio.Event()  # set when an instruction has arrived
        self.stopping = False  # set to hand the job on after the current step
        self._ends_at: datetime | None = None  # when even a step under way has to end

    async def run(self) -> None:
        """Raises `LeaseLost` when somebody else has the job now."""
        try:
            await self._run()
        finally:
            await self._crew.close()
            await self._amender.close()

    async def _run(self) -> None:
        while True:
            self._ends_at = None  # of the step before, which has ended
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
        while await inbox.apply(self.hold, self._crew) and not self.stopping:
            job = await self._begin()
            if job is None:
                return
            try:
                self._ends_at = await self._deadline(job)
                await self.hold.prepare()
                self._crew.check()
                await self._step(job)
                await trouble.recovered(self.hold, job)
            except LeaseLost:
                raise
            except Exception as error:  # noqa: BLE001 - every error has a meaning for the job
                await self._crew.rest()  # what others have begun is not thrown away
                await trouble.handle(self.hold, error)
            await self._keep_copies()
            if (await self.hold.read()).status != JobStatus.RUNNING:
                return
        if self.stopping:
            await self._crew.rest()
        await self._keep_copies()  # a program may have been broken off

    async def _keep_copies(self) -> None:
        """What a program changed and could not be stored yet. After this the job may rest for
        longer than the sandbox remembers it."""
        await self.hold.kit.work_copies.settle(self.hold.job_id, epoch=self.hold.lease.epoch)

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
        """What exists then is stored, checked and delivered. That comes before ending a step."""
        if job.phase != Phase.WORK:
            return None
        limits = await self.hold.kit.policy.effective(job.id)
        until = await deadline_of_work(self.hold, job, limits)
        return until if until is not None and until > self.hold.kit.clock.now() else None

    async def _step(self, job: JobRow) -> None:
        match job.phase:
            case Phase.TRIAGE:
                await triage(self.hold, job)
            case Phase.BRIEF:
                await agree(self.hold)
            case Phase.WORK if job.closing_steps is not None:
                await closing.close_step(self.hold, self._crew)
            case Phase.WORK:
                await self._amender.before_step()
                await work(self.hold, self._crew)
            case Phase.CHECK:
                await self._amender.before_checks()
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
            await self._crew.look()
            await inbox.pass_on(self.hold, self._crew)
            return await inbox.is_urgent(self.hold)
        except DATABASE_AWAY:
            return False
