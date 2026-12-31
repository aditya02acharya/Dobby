"""Which worker acts on which job.

A worker holds a job through a lease that it keeps renewing. Each claim raises the job's `epoch`,
and every write of the engine goes through `Leases.write`, which compares it. A worker that was
paused, cut off or replaced can therefore not change a job that has moved on without it.
"""

from collections.abc import AsyncGenerator, Collection
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, and_, case, exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from dobby.contract import CommandKind, CommandStatus, JobStatus
from dobby.core.clock import Clock
from dobby.store.job_state import run_clock
from dobby.store.session import Database
from dobby.store.tables import CommandRow, EventRow, JobRow

_CLAIM_LOCK = 0x0D0BB2  # so that two workers together respect `max_parallel_jobs`
_LIVE = (JobStatus.QUEUED, JobStatus.RUNNING)
_STOPS = (CommandKind.CANCEL, CommandKind.PAUSE)  # these do not wait for a free place
UNBLOCKING = (
    "question.answered",
    "action.decided",
    "action.finished",
    "limits.changed",
    "model.changed",
    "brief.changed",
)
UNBLOCKING_FOR_ALL = ("settings.changed", "gateway.changed")


class LeaseLost(Exception):
    """Another worker or a person has taken the job over. Stop at once and write nothing."""


@dataclass(frozen=True)
class Lease:
    job_id: str
    owner: str
    epoch: int


class Leases:
    def __init__(
        self, database: Database, clock: Clock, owner: str, *, seconds: float = 45
    ) -> None:
        self._database = database
        self._clock = clock
        self.owner = owner
        self.seconds = seconds

    async def claim(self, max_parallel: int, *, except_for: Collection[str] = ()) -> Lease | None:
        """Take the job whose turn it is, or None when there is nothing to do or no free place.

        `except_for` are those this worker still has, whatever became of their leases.
        """
        now = self._clock.now()
        async with self._database.session() as session:
            await session.execute(select(func.pg_advisory_xact_lock(_CLAIM_LOCK)))
            busy = await session.scalar(select(func.count()).where(JobRow.lease_until > now))
            full = (busy or 0) >= max_parallel
            job = await session.scalar(
                select(JobRow)
                .where(
                    JobRow.id.not_in(list(except_for)),
                    or_(JobRow.lease_until.is_(None), JobRow.lease_until <= now),
                    _has_command(*_STOPS) if full else _wants_a_worker(now),
                )
                .order_by(*_fair_order(now))
                .limit(1)
                .with_for_update(skip_locked=True, of=JobRow)
            )
            if job is None:
                return None
            if job.clock == "working":
                # The last worker died at some moment before its lease ended. That is the latest
                # point up to which it can have worked; the rest was waiting for this worker.
                run_clock(job, "waiting", min(now, job.lease_until or now))
            job.epoch += 1
            job.lease_owner = self.owner
            job.lease_until = now + timedelta(seconds=self.seconds)
            job.wake_at = None
            return Lease(job.id, self.owner, job.epoch)

    async def renew(self, lease: Lease) -> bool:
        """False when the job is no longer ours."""
        until = self._clock.now() + timedelta(seconds=self.seconds)
        async with self._database.session() as session:
            renewed = await session.scalar(
                update(JobRow)
                .where(*self._held(lease))
                .values(lease_until=until)
                .returning(JobRow.id)
            )
        return renewed is not None

    async def release(self, lease: Lease) -> None:
        """Let another worker have it at once. The time until then does not count as work."""
        async with self._database.session() as session:
            job = await session.scalar(select(JobRow).where(*self._held(lease)).with_for_update())
            if job is None:
                return
            if job.clock == "working":
                run_clock(job, "waiting", self._clock.now())
            job.lease_owner = job.lease_until = None

    @asynccontextmanager
    async def write(self, lease: Lease) -> AsyncGenerator[tuple[AsyncSession, JobRow]]:
        """A short transaction on a job we hold. Raises `LeaseLost` when we do not."""
        async with self._database.session() as session:
            job = await session.scalar(select(JobRow).where(*self._held(lease)).with_for_update())
            if job is None:
                raise LeaseLost(lease.job_id)
            yield session, job

    def _held(self, lease: Lease) -> tuple[ColumnElement[bool], ...]:
        return (
            JobRow.id == lease.job_id,
            JobRow.epoch == lease.epoch,
            JobRow.lease_owner == lease.owner,
        )


def _wants_a_worker(now: datetime) -> ColumnElement[bool]:
    due = or_(JobRow.wake_at.is_(None), JobRow.wake_at <= now)
    return or_(
        and_(JobRow.status.in_(_LIVE), due),
        # Also a job that has ended: the instruction came in the moment in which it did.
        and_(JobRow.status != JobStatus.PAUSED, _has_command(*CommandKind)),
        and_(
            JobRow.status == JobStatus.PAUSED,
            _has_command(CommandKind.RESUME, CommandKind.FINISH, CommandKind.CANCEL),
        ),
        and_(JobRow.status == JobStatus.WAITING, JobRow.wake_at <= now),
        and_(JobRow.status == JobStatus.WAITING, _unblocked_since_it_waits()),
    )


def _has_command(*kinds: CommandKind) -> ColumnElement[bool]:
    return exists().where(
        CommandRow.job_id == JobRow.id,
        CommandRow.status == CommandStatus.RECEIVED,
        CommandRow.kind.in_(kinds),
    )


def _unblocked_since_it_waits() -> ColumnElement[bool]:
    """Something a person did after the job began to wait. Read from the event log, so nothing is
    lost when it happened while no worker was running."""
    status = aliased(EventRow)
    began = (
        select(func.max(status.seq))
        .where(status.job_id == JobRow.id, status.type == "job.status")
        .correlate(JobRow)
        .scalar_subquery()
    )
    return exists().where(
        EventRow.seq > func.coalesce(began, 0),
        or_(
            and_(EventRow.job_id == JobRow.id, EventRow.type.in_(UNBLOCKING)),
            and_(
                EventRow.job_id.is_(None),
                EventRow.type.in_(UNBLOCKING_FOR_ALL),
                JobRow.waiting_for.in_(("limit", "day_limit", "model")),
            ),
        ),
    )


def _fair_order(now: datetime) -> tuple[ColumnElement[Any], ...]:
    """Instructions first, then interrupted work. After that everyone gets a turn: a job waits
    behind those of people who have fewer jobs running, and behind older ones."""
    other = aliased(JobRow)
    running_for_requester = (
        select(func.count())
        .where(
            other.lease_until > now,
            other.requested_by_id.is_not_distinct_from(JobRow.requested_by_id),
        )
        .correlate(JobRow)
        .scalar_subquery()
    )
    return (
        case((_has_command(*_STOPS), 0), else_=1),
        case((JobRow.status == JobStatus.RUNNING, 0), else_=1),
        running_for_requester.expression,
        case((JobRow.standing_id.is_(None), 0), else_=1),
        JobRow.created_at.expression,
        JobRow.id.expression,
    )
