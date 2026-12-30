"""Giving jobs to this worker, keeping them, and handing them on when it stops."""

import asyncio
import contextlib
import logging
from contextlib import aclosing
from dataclasses import dataclass

import psycopg
from sqlalchemy.exc import SQLAlchemyError

from dobby.contract import TraceEvent

from .kit import Kit
from .lease import UNBLOCKING, UNBLOCKING_FOR_ALL, Lease, LeaseLost
from .leftovers import close_ended_jobs
from .run import JobRun

log = logging.getLogger(__name__)

_DATABASE_TROUBLE = (SQLAlchemyError, psycopg.Error, OSError, TimeoutError)
_LOOK_EVERY = 2.0  # seconds, for jobs that wake by the clock
_GRACE = 8.0  # seconds that a step may take to end when the worker stops
_TIDY_EVERY = 30.0  # seconds between looks for what a killed worker left of an ended job
_REST = 15.0  # seconds before a job whose work broke off is tried again
_MAY_FREE_WORK = {"job.created", "job.status", "command.received", *UNBLOCKING, *UNBLOCKING_FOR_ALL}
_WORKERS = ("engine", "agent")


@dataclass
class _Running:
    run: JobRun
    task: asyncio.Task[None]


class Supervisor:
    """`Leases` makes sure that several of these, in several processes, do not get in each other's
    way. Waiting here is real time and never the injected clock, which only says when things are."""

    def __init__(self, kit: Kit, *, look_every: float = _LOOK_EVERY, grace: float = _GRACE) -> None:
        self._kit = kit
        self._look_every = look_every
        self._grace = grace
        self._running: dict[str, _Running] = {}
        self._resting: dict[str, float] = {}  # until when
        self._look = asyncio.Event()
        self._stopping = False

    async def run(self) -> None:
        """Until `stop` is called. Then steps under way may end, and every lease is given back."""
        following = asyncio.create_task(self._follow())
        tidying = asyncio.create_task(self._tidy())
        try:
            while not self._stopping:
                self._look.clear()
                await self._fill()
                with contextlib.suppress(TimeoutError):
                    async with asyncio.timeout(self._look_every):
                        await self._look.wait()
        finally:
            following.cancel()
            tidying.cancel()
            await asyncio.gather(following, tidying, return_exceptions=True)
            await self._drain()

    def stop(self) -> None:
        self._stopping = True
        self._look.set()

    @property
    def running(self) -> list[str]:
        """The jobs this worker is acting on."""
        return list(self._running)

    async def _fill(self) -> None:
        try:
            while not self._stopping:
                settings = await self._kit.preferences.get()
                lease = await self._kit.leases.claim(
                    settings.max_parallel_jobs, except_for={*self._running, *self._at_rest()}
                )
                if lease is None:
                    return
                run = JobRun(self._kit, lease)
                task = asyncio.create_task(self._look_after(run))
                self._running[lease.job_id] = _Running(run, task)
        except _DATABASE_TROUBLE as error:
            log.warning("Could not look for work: %s", error)

    def _at_rest(self) -> list[str]:
        """Jobs to leave alone for now, so that one that always breaks off does not keep us busy."""
        now = asyncio.get_running_loop().time()
        self._resting = {job_id: until for job_id, until in self._resting.items() if until > now}
        return list(self._resting)

    async def _look_after(self, run: JobRun) -> None:
        lease = run.hold.lease
        work = asyncio.create_task(run.run())
        keeping = asyncio.create_task(self._keep(lease))
        try:
            await asyncio.wait({work, keeping}, return_when=asyncio.FIRST_COMPLETED)
            if not work.done():
                log.warning("Lost the lease of %s, so its work stops here", lease.job_id)
        finally:
            work.cancel()
            keeping.cancel()
            await asyncio.gather(work, keeping, return_exceptions=True)
            self._report(lease, work)
            try:
                await self._kit.leases.release(lease)
            except _DATABASE_TROUBLE as error:
                log.warning("Could not give back %s, so it waits: %s", lease.job_id, error)
            self._running.pop(lease.job_id, None)
            self._look.set()

    def _report(self, lease: Lease, work: asyncio.Task[None]) -> None:
        if work.cancelled():
            return
        error = work.exception()
        if isinstance(error, LeaseLost):
            log.info("Somebody else has %s now", lease.job_id)
        elif error is not None:
            log.error("The work on %s broke off", lease.job_id, exc_info=error)
            self._resting[lease.job_id] = asyncio.get_running_loop().time() + _REST

    async def _keep(self, lease: Lease) -> None:
        """Renew until the job is no longer ours, or may no longer be."""
        now = asyncio.get_running_loop().time
        seconds = self._kit.leases.seconds
        renewed_at = now()
        while True:
            await asyncio.sleep(seconds / 5)
            asked_at = now()
            try:
                async with asyncio.timeout(seconds / 5):
                    if not await self._kit.leases.renew(lease):
                        return
                renewed_at = asked_at
            except _DATABASE_TROUBLE as error:
                log.warning("Could not renew the lease of %s: %s", lease.job_id, error)
            if now() - renewed_at > seconds * 0.6:
                return  # by the time we can ask again, another worker may have it

    async def _follow(self) -> None:
        """Pass on what happens elsewhere, so that nobody has to wait for the next look."""
        while True:
            try:
                after = await self._kit.events.head()
                async with aclosing(self._kit.events.follow(after)) as events:
                    async for event in events:
                        self._notice(event)
            except _DATABASE_TROUBLE as error:
                log.warning("Lost sight of the event log: %s", error)
            except Exception:  # without this, every job would still go on, only more slowly
                log.exception("Following the event log failed")
            await asyncio.sleep(1)

    async def _tidy(self) -> None:
        """Now, for what the worker before us left, and from time to time for the others'."""
        while True:
            try:
                await close_ended_jobs(self._kit)
            except _DATABASE_TROUBLE as error:
                log.warning("Could not look for what ended jobs left open: %s", error)
            except Exception:  # every job still goes on without this
                log.exception("Closing what ended jobs left open failed")
            await asyncio.sleep(_TIDY_EVERY)

    def _notice(self, event: TraceEvent) -> None:
        running = self._running.get(event.job_id or "")
        if running is None:
            if event.type in _MAY_FREE_WORK:
                self._look.set()
        elif event.actor not in _WORKERS:  # whatever a person does may concern an agent at work
            running.run.wake.set()

    async def _drain(self) -> None:
        tasks = {running.task for running in self._running.values()}
        for running in self._running.values():
            running.run.stopping = True
        if tasks:
            await asyncio.wait(tasks, timeout=self._grace)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
