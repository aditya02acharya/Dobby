"""When the work has to end, why it did, and the money that is kept for ending it well.

`JobRow.closing_steps` is None while the work goes on. From `begin` on, `closing` does the rest.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.budget.prices import Prices
from dobby.contract import CommandKind, CommandStatus, EndedBy, JobMode, Limits, Phase, StrandRole
from dobby.core.tokens import text_tokens
from dobby.gateway.tokens import most_tokens
from dobby.store.job_state import NEXT_RUN
from dobby.store.tables import (
    ClauseRow,
    CommandRow,
    DeliverableRow,
    JobRow,
    MessageRow,
    RoundRow,
    StrandRow,
)

from .kit import MAX_REPAIRS, Hold
from .stall import Level

CLOSING_STEPS = 3
NOT_BEGUN = CLOSING_STEPS + 1  # decided, and nobody has looked yet what is missing
_SIZES = ((30_000, 8_000), (20_000, 4_000), (20_000, 2_000))  # tokens of one question and answer
_MOST_OF_WORK = 5  # one closing step may cost at most this part of the money for work
_SHORTEST = timedelta(minutes=3)


async def begin(hold: Hold, session: AsyncSession, job: JobRow) -> None:
    """From here on nothing new is looked for. In the caller's transaction, which also holds the
    reason, so that both are there or neither."""
    job.repairs = MAX_REPAIRS  # sending it back would be new work
    if job.closing_steps is not None:
        return
    if job.phase in (Phase.TRIAGE, Phase.CHECK):  # nothing is promised yet, or it is done
        job.closing_steps = 0
        await hold.enter(session, job, Phase.CHECK)
        return
    job.closing_steps = NOT_BEGUN
    await hold.kit.events.append(session, job.id, "closing.started", {"step": job.step})
    await hold.enter(session, job, Phase.WORK)


def ahead(limits: Limits, opened_at: datetime) -> timedelta:
    """How long before the deadline the closing begins: a tenth of the time for this round, at
    least three minutes, and never more than a third of a short one."""
    if limits.deadline_at is None:
        return timedelta(0)
    span = max(limits.deadline_at - opened_at, timedelta(0))
    minutes = limits.working_minutes
    time = span if minutes is None else min(span, timedelta(minutes=minutes))
    return min(max(_SHORTEST, time / 10), span / 3)


async def deadline_of_work(hold: Hold, job: JobRow, limits: Limits) -> datetime | None:
    """When the work has to stop, so that what there is can still be stored and checked."""
    if limits.deadline_at is None or job.closing_steps is not None or job.phase != Phase.WORK:
        return limits.deadline_at
    async with hold.kit.database.session() as session:
        opened_at = await session.scalar(
            select(RoundRow.opened_at).where(
                RoundRow.job_id == job.id, RoundRow.number == job.round
            )
        )
    return limits.deadline_at - ahead(limits, opened_at or job.created_at)


@dataclass(frozen=True)
class StepSize:
    question: int  # tokens
    answer: int
    usd: Decimal  # the most it can cost, and nothing when that is not known


def size_of_step(prices: Prices | None, binding_tokens: int, work_cap: Decimal | None) -> StepSize:
    """The largest closing step that takes no more than its part of the money for work. Without
    enough money for any, the smallest, for which nothing is kept."""
    sizes = [(max(question, 2 * binding_tokens), answer) for question, answer in _SIZES]
    if prices is None:
        return StepSize(*sizes[0], Decimal(0))
    for question, answer in sizes:
        cost = prices.most(most_tokens(question), answer)
        if work_cap is None or cost * _MOST_OF_WORK <= work_cap:
            return StepSize(question, answer, cost)
    return StepSize(*sizes[-1], Decimal(0))


async def keep_money(hold: Hold, job: JobRow) -> None:
    """Before a step of the work: what closing would cost now, with this model and this brief."""
    size = await size_for(hold, job)
    # Without the job's row: whoever pays for a call locks the counter first and that row after it.
    async with hold.kit.database.session() as session:
        await hold.kit.budget.keep_for_closing(session, job.id, size.usd)


async def size_for(hold: Hold, job: JobRow) -> StepSize:
    """Raises `ModelUnfit` when the model is not there any more."""
    await hold.model(job.model)
    prices = (await hold.kit.catalogue.known(job.model)).facts.prices()
    async with hold.kit.database.session() as session:
        lines = await session.scalars(select(ClauseRow.text).where(ClauseRow.job_id == job.id))
        binding = text_tokens("\n".join([job.request, *lines]))
    return size_of_step(prices, binding, await hold.kit.budget.work_cap(job.id))


async def ended_by(session: AsyncSession, job: JobRow) -> EndedBy:
    if job.closing_steps is None:
        return EndedBy.SILENT if await _fell_silent(session, job) else EndedBy.HANDED_IN
    if job.stall_level == Level.STOP:
        return EndedBy.STUCK
    last = await session.scalar(
        select(CommandRow)
        .where(
            CommandRow.job_id == job.id,
            CommandRow.status == CommandStatus.APPLIED,
            CommandRow.kind.in_((CommandKind.STEER, CommandKind.REVISE, CommandKind.FINISH)),
        )
        .order_by(CommandRow.number.desc())
        .limit(1)
    )
    if last is not None and last.kind == CommandKind.FINISH:
        return EndedBy.NEXT_RUN if last.by == NEXT_RUN else EndedBy.FINISH
    return EndedBy.DEADLINE


async def _fell_silent(session: AsyncSession, job: JobRow) -> bool:
    """The last thing the lead did was to write a text that no file holds."""
    raw = await session.scalar(
        select(MessageRow.raw)
        .join(StrandRow, StrandRow.id == MessageRow.strand_id)
        .where(MessageRow.job_id == job.id, MessageRow.role == "assistant")
        .where(StrandRow.role == StrandRole.LEAD)
        .order_by(MessageRow.position.desc())
        .limit(1)
    )
    if raw is None or raw.get("tool_calls"):
        return False
    written = select(func.count()).select_from(DeliverableRow)
    of_job = written.where(DeliverableRow.job_id == job.id, DeliverableRow.current_version > 0)
    return not (job.mode == JobMode.DIRECT and await session.scalar(of_job))
