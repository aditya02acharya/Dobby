"""The one place where money for model calls is set aside, counted and given back.

A call first reserves the most it can cost, in one conditional update of each counter it falls
under, so calls that run side by side cannot together pass a limit that each would respect alone.
Afterwards the reservation is replaced by what was used. When nobody can say what was used, the
whole reservation counts as spent: unknown is never treated as nothing.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Protocol, cast
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, func, inspect, select, true, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import (
    CostBasis,
    EffectiveLimits,
    Settings,
    SpendEntry,
    SpendPurpose,
    SpendSummary,
)
from dobby.core.clock import Clock
from dobby.gateway.types import ModelCall, Usage
from dobby.organisation.preferences import Preferences
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import DayBudgetRow, JobBudgetRow, SpendEntryRow

from . import statement
from .errors import BudgetExceeded, PriceUnknown
from .prices import Prices
from .rounds import Cap, count_for_its_round, room_of_round

CHECKING_SHARE = Decimal("0.15")
"""The part of a job's budget that only checks may use, so that finished work can be proved."""

LONGEST_CALL = timedelta(hours=1)
"""The client ends every call before this. An older reservation has lost its owner."""

_NOTHING = Decimal(0)
_MAY_USE_WHAT_CLOSING_NEEDS = frozenset({SpendPurpose.REVIEW, SpendPurpose.CLOSING})
_TOO_LITTLE_LEFT = {
    "job": "This step could cost up to ${needed}, and ${left} of the job's budget is left for it. "
    "Raise the budget, choose a cheaper model, or finish with what exists.",
    "day": "This step could cost up to ${needed}, and ${left} of today's limit for all jobs is "
    "left. Wait until tomorrow, or ask an owner to raise it.",
}

type _Counter = type[JobBudgetRow] | type[DayBudgetRow]


class LimitsReader(Protocol):
    """`actions.Policy`, as far as spending needs it."""

    async def effective(self, job_id: str) -> EffectiveLimits: ...


@dataclass(frozen=True)
class Estimate:
    """The most a call can use. Without prices, nobody can say what that costs."""

    input_tokens: int
    output_tokens: int
    prices: Prices | None

    @property
    def usd(self) -> Decimal | None:
        if self.prices is None:
            return None
        return self.prices.most(self.input_tokens, self.output_tokens)


@dataclass(frozen=True)
class Reservation:
    id: str  # of the spend entry
    day: date
    usd: Decimal
    prices: Prices | None


@dataclass(frozen=True)
class _Caps:
    job: Decimal | None  # what this purpose may use of the job's budget
    day: Decimal | None
    allow_unknown: bool
    date: date
    keeps_closing: bool = False  # leave alone what is kept for the closing steps


class Budget:
    def __init__(
        self,
        database: Database,
        events: EventLog,
        clock: Clock,
        preferences: Preferences,
        limits: LimitsReader,
    ) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._preferences = preferences
        self._limits = limits

    async def reserve(
        self, call: ModelCall, estimate: Estimate, *, retry: bool = False
    ) -> Reservation:
        """Set aside the most this call can cost. Raises BudgetExceeded or PriceUnknown.

        A retry is entered as one, and may use the same money as the call it repeats.
        """
        caps = await self._caps(call.job_id, call.purpose)
        needed = estimate.usd
        if needed is None and not caps.allow_unknown and (caps.job, caps.day) != (None, None):
            raise PriceUnknown(
                f"The price of {call.model_ref} is not known, so a spending limit cannot be kept. "
                "Enter its price under Models, allow unknown prices, or choose another model."
            )
        entry = SpendEntryRow(
            job_id=call.job_id,
            strand_id=call.strand_id,
            run_id=call.run_id,
            day=caps.date,
            purpose=SpendPurpose.RETRY if retry else call.purpose,
            model=call.model_ref,
            reserved_usd=needed or _NOTHING,
            at=self._clock.now(),
        )
        async with self._database.session() as session:
            # Always the job first and then the day, so that two reservations cannot deadlock.
            if call.job_id is not None:
                room = room_of_round(caps.job, keeps_closing=caps.keeps_closing)
                await self._hold(session, JobBudgetRow, call.job_id, needed, room)
            await self._hold(session, DayBudgetRow, caps.date, needed, caps.day)
            session.add(entry)
        return Reservation(entry.id, caps.date, entry.reserved_usd, estimate.prices)

    async def settle(self, r: Reservation, usage: Usage) -> None:
        """Replace the reservation by what was used. Harmless to repeat, also after `recover`."""
        reported, computed = usage.cost_usd, None
        if usage.reported and r.prices is not None:
            computed = r.prices.cost(usage)
        if reported is not None and (reported > 0 or not computed):
            await self._close(r, reported, CostBasis.REPORTED, usage)
        elif computed is not None:
            # Also when the gateway says zero for a model with a price: some do so for models they
            # have no price for.
            await self._close(r, computed, CostBasis.COMPUTED, usage)
        else:
            most = r.usd if r.prices is not None else None
            await self._close(r, most, CostBasis.UNKNOWN, usage)

    async def release(self, r: Reservation) -> None:
        """Give the reservation back: the call was refused or never sent, so it cost nothing."""
        await self._close(r, _NOTHING, CostBasis.COMPUTED, Usage())

    async def correct(self, entry_id: str, usage: Usage) -> None:
        """Enter a cost that was found out after the call was settled as unknown."""
        async with self._database.session() as session:
            entry = await session.get(SpendEntryRow, entry_id)
        if entry is not None and usage.cost_usd is not None:
            await self.settle(Reservation(entry.id, entry.day, entry.reserved_usd, None), usage)

    async def recover(self, job_id: str | None = None) -> int:
        """Settle reservations nobody will settle any more, at their full amount.

        With a job: all of them. Call it after taking over a job, when no call for it is running.
        Without: those older than any call can last. Call it regularly.
        """
        lost = select(SpendEntryRow).where(~SpendEntryRow.settled)
        if job_id is not None:
            lost = lost.where(SpendEntryRow.job_id == job_id)
        else:
            lost = lost.where(SpendEntryRow.at < self._clock.now() - LONGEST_CALL)
        async with self._database.session() as session:
            entries = (await session.scalars(lost)).all()
        for entry in entries:
            # Without a price nothing was reserved, and what it cost stays unknown.
            most = entry.reserved_usd or None
            reservation = Reservation(entry.id, entry.day, entry.reserved_usd, None)
            await self._close(reservation, most, CostBasis.UNKNOWN, Usage())
        return len(entries)

    async def keep_open_calls(self, session: AsyncSession, job_id: str) -> None:
        """Before a job is deleted, in the same transaction: its open reservations stay.

        They still hold a part of the day's limit. The call's own worker settles them, or
        `recover` does when that worker has crashed. Deleted with the job, they would hold it
        until the day is over.
        """
        await session.execute(
            update(SpendEntryRow)
            .where(SpendEntryRow.job_id == job_id, ~SpendEntryRow.settled)
            .values(job_id=None, strand_id=None)
        )

    async def keep_for_closing(self, session: AsyncSession, job_id: str, amount: Decimal) -> None:
        """Nothing but reviews and the closing steps may use this much of the round's budget."""
        added = insert(JobBudgetRow).values(job_id=job_id, closing_usd=amount)
        changed = {"closing_usd": amount}
        await session.execute(added.on_conflict_do_update(index_elements=["job_id"], set_=changed))

    async def work_cap(self, job_id: str) -> Decimal | None:
        """What a round may spend on work: its budget without the part for checks. None: no limit.
        What is kept for closing is still in it."""
        settings = await self._preferences.get()
        return _for_work(_cap(await self._limits.effective(job_id), settings))

    async def summary(self, job_id: str) -> SpendSummary:
        """Totals and the budget. Costs nobody reported are counted there, not shown as zero."""
        limits = await self._limits.effective(job_id)
        async with self._database.session() as session:
            return await statement.summary(session, job_id, limits.budget_usd)

    async def entries(self, job_id: str) -> list[SpendEntry]:
        async with self._database.session() as session:
            return await statement.entries(session, job_id)

    async def _caps(self, job_id: str | None, purpose: SpendPurpose) -> _Caps:
        settings = await self._preferences.get()
        now = self._clock.now().astimezone(ZoneInfo(settings.timezone))
        day_cap = settings.organisation.max_day_usd
        if job_id is None:
            # A person started the probe by hand, and it is the way to learn about a new model.
            consent = purpose == SpendPurpose.PROBE or settings.defaults.allow_unknown_price
            return _Caps(None, day_cap, consent, now.date())
        limits = await self._limits.effective(job_id)
        cap = _cap(limits, settings)
        if purpose != SpendPurpose.REVIEW:
            cap = _for_work(cap)
        keeps = purpose not in _MAY_USE_WHAT_CLOSING_NEEDS
        return _Caps(cap, day_cap, limits.allow_unknown_price, now.date(), keeps)

    async def _hold(
        self,
        session: AsyncSession,
        counter: _Counter,
        key: str | date,
        needed: Decimal | None,
        cap: Cap,
    ) -> None:
        key_column = _key_of(counter)
        await session.execute(
            insert(counter).values({key_column.key: key}).on_conflict_do_nothing()
        )
        held = await session.scalar(
            update(counter)
            .where(key_column == key, _fits(counter, needed, cap))
            .values(reserved_usd=counter.reserved_usd + (needed or _NOTHING))
            .returning(key_column)
        )
        if held is None:
            row = await session.get_one(counter, key)
            # Worked out by the database, in the words of the condition that failed.
            room = select(func.coalesce(cap, _NOTHING)).where(key_column == key)
            most = cast("Decimal", await session.scalar(room))
            left = max(most - row.spent_usd - row.reserved_usd, _NOTHING)
            scope = "job" if counter is JobBudgetRow else "day"
            raise BudgetExceeded(
                _TOO_LITTLE_LEFT[scope].format(needed=_cents(needed), left=_cents(left)),
                scope=scope,
                needed=needed or _NOTHING,
                available=left,
                underway=row.reserved_usd,
            )

    async def _close(
        self, r: Reservation, actual: Decimal | None, basis: CostBasis, usage: Usage
    ) -> None:
        async with self._database.session() as session:
            entry = await session.get(SpendEntryRow, r.id, with_for_update=True)
            if entry is None:  # deleted without `keep_open_calls`, but the day outlives it
                await _count(session, DayBudgetRow, r.day, r.usd, actual or _NOTHING, 0)
                return
            better = entry.basis == CostBasis.UNKNOWN and basis != CostBasis.UNKNOWN
            if entry.settled and not better:
                return
            held = _NOTHING if entry.settled else entry.reserved_usd
            spent = (actual or _NOTHING) - (entry.actual_usd or _NOTHING)
            unknown = int(basis == CostBasis.UNKNOWN) - int(entry.settled)
            if entry.job_id is not None:
                await _count(session, JobBudgetRow, entry.job_id, held, spent, unknown)
                await count_for_its_round(session, entry.job_id, entry.at, spent)
            await _count(session, DayBudgetRow, entry.day, held, spent, unknown)
            entry.actual_usd, entry.basis = actual, basis
            entry.input_tokens = usage.input_tokens
            entry.cached_tokens = usage.cached_tokens
            entry.output_tokens = usage.output_tokens
            entry.provider = usage.provider or entry.provider
            entry.generation_id = usage.generation_id or entry.generation_id
            entry.settled, entry.settled_at = True, self._clock.now()
            if entry.job_id is not None:
                data = {
                    "entry_id": entry.id,
                    "purpose": entry.purpose,
                    "model": entry.model,
                    "strand_id": entry.strand_id,
                    "usd": None if actual is None else format(actual, "f"),
                    "basis": basis,
                }
                await self._events.append(session, entry.job_id, "spend", data)


def _key_of(counter: _Counter) -> ColumnElement[Any]:
    [column] = inspect(counter).primary_key
    return column


def _cap(limits: EffectiveLimits, settings: Settings) -> Decimal | None:
    """A budget that is not firm is a target. The organisation's own limit always holds."""
    return limits.budget_usd if limits.budget_firm else settings.organisation.max_job_usd


def _for_work(cap: Decimal | None) -> Decimal | None:
    return None if cap is None else cap - cap * CHECKING_SHARE


def _fits(row: _Counter, needed: Decimal | None, cap: Cap) -> ColumnElement[bool]:
    """A free call always fits. One of unknown price fits only while something is left."""
    if cap is None or needed == 0:
        return true()
    if needed is None:
        return row.spent_usd + row.reserved_usd < cap
    return row.spent_usd + row.reserved_usd + needed <= cap


async def _count(
    session: AsyncSession,
    row: _Counter,
    key: str | date,
    held: Decimal,
    spent: Decimal,
    unknown: int,
) -> None:
    await session.execute(
        update(row)
        .where(_key_of(row) == key)
        .values(
            reserved_usd=func.greatest(row.reserved_usd - held, 0),
            spent_usd=row.spent_usd + spent,
            unknown_calls=row.unknown_calls + unknown,
        )
    )


def _cents(amount: Decimal | None) -> str:
    """Enough digits to tell small amounts from zero."""
    if amount is None:
        return "?"
    return format(amount.quantize(Decimal("0.01" if amount >= 1 else "0.0001")), "f")
