"""Values that several deliverables repeat, so that a change reaches all of them."""

from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Fact
from dobby.core.clock import Clock
from dobby.core.errors import Invalid, NotFound
from dobby.evidence.records import current_texts
from dobby.store.blobs import Blobs
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import ClaimRow, DeliverableRow, FactRow

from .mentions import mentioned, mentions
from .records import lock_job


@dataclass(frozen=True)
class Occurrence:
    """A place where a fact's value literally appears."""

    deliverable_id: str
    version: int
    where: str  # "line 12", "Costs!B4", "slide 3"
    text: str  # the line or cell


class Facts:
    def __init__(self, database: Database, events: EventLog, blobs: Blobs, clock: Clock) -> None:
        self._database = database
        self._events = events
        self._blobs = blobs
        self._clock = clock

    async def record(
        self,
        job_id: str,
        key: str,
        value: str,
        *,
        unit: str = "",
        claim_number: int | None = None,
        deliverable_ids: Sequence[str] = (),
    ) -> Fact:
        """Record a value, or change it. A change marks every deliverable that has it as stale."""
        key, value, unit = " ".join(key.split()), " ".join(value.split()), unit.strip()
        if not key or not value:
            raise Invalid("A fact needs a name and a value, such as “total cost” and “412,000”.")
        async with self._database.session() as session:
            await lock_job(session, job_id)
            texts = await self._texts(session, job_id)
            claim_id = await _claim(session, job_id, claim_number)
            rows = {
                row.id: row
                for row in await session.scalars(
                    select(DeliverableRow).where(DeliverableRow.job_id == job_id)
                )
            }
            if unknown := set(deliverable_ids) - set(rows):
                raise NotFound(f"This job has no deliverable {min(unknown)}.")
            fact = await session.scalar(
                select(FactRow).where(FactRow.job_id == job_id, FactRow.key == key)
            )
            now = self._clock.now()
            old = fact.value if fact else None
            if fact is None:
                fact = FactRow(job_id=job_id, key=key, value=value, unit=unit, changed_at=now)
                session.add(fact)
            using = {each for each, text in texts.items() if mentioned(text, old or value)}
            linked = using | set(fact.deliverable_ids) | set(deliverable_ids)
            fact.deliverable_ids = [each for each in rows if each in linked]
            fact.claim_id = claim_id or fact.claim_id
            if unit:
                fact.unit = unit
            if old is not None and old != value:
                fact.previous_values = [
                    *(each for each in fact.previous_values if each not in (old, value)),
                    old,
                ]
                fact.value, fact.changed_at = value, now
                await self._mark_stale(
                    session, fact, old, [rows[each] for each in fact.deliverable_ids]
                )
            await session.flush()
            return Fact.model_validate(fact)

    async def _mark_stale(
        self, session: AsyncSession, fact: FactRow, old: str, dependants: Sequence[DeliverableRow]
    ) -> None:
        unit = f" {fact.unit}" if fact.unit else ""
        reason = f"“{fact.key}” changed from {old} to {fact.value}{unit}."
        data = {"fact_id": fact.id, "key": fact.key, "from": old, "to": fact.value}
        ids = fact.deliverable_ids
        await self._events.append(
            session, fact.job_id, "fact.changed", data | {"deliverable_ids": ids}
        )
        for row in dependants:
            if not row.current_version:
                continue
            row.stale_reason = reason
            await self._events.append(
                session,
                fact.job_id,
                "deliverable.stale",
                {"deliverable_id": row.id, "title": row.title, "reason": reason},
            )

    async def of_job(self, job_id: str) -> list[Fact]:
        async with self._database.session() as session:
            rows = await session.scalars(
                select(FactRow).where(FactRow.job_id == job_id).order_by(FactRow.key)
            )
            return [Fact.model_validate(row) for row in rows]

    async def occurrences(self, job_id: str, key: str) -> list[Occurrence]:
        """Where the value appears in the current version of each deliverable."""
        async with self._database.session() as session:
            fact = await session.scalar(
                select(FactRow).where(FactRow.job_id == job_id, FactRow.key == key)
            )
            numbers = {
                row.id: row.current_version
                for row in await session.scalars(
                    select(DeliverableRow).where(DeliverableRow.job_id == job_id)
                )
            }
            texts = await self._texts(session, job_id)
        if fact is None:
            raise NotFound(f"No fact called “{key}” is recorded.")
        return [
            Occurrence(deliverable, numbers[deliverable], found.where, found.text)
            for deliverable, text in texts.items()
            for found in mentions(text, fact.value)
        ]

    async def _texts(self, session: AsyncSession, job_id: str) -> dict[str, str]:
        stored = await current_texts(session, job_id)
        return {each: await self._blobs.get_text(sha) for each, sha in stored.items()}


async def link_new_version(session: AsyncSession, row: DeliverableRow, text: str) -> None:
    """Remember which facts the new version states, and whether it still has an old value."""
    reason = None
    for fact in await session.scalars(select(FactRow).where(FactRow.job_id == row.job_id)):
        current = mentioned(text, fact.value)
        if current and row.id not in fact.deliverable_ids:
            fact.deliverable_ids = [*fact.deliverable_ids, row.id]
        outdated = next((v for v in reversed(fact.previous_values) if mentioned(text, v)), None)
        if outdated and not current:  # with both, the text tells how the value changed
            reason = f"It still says {outdated} for “{fact.key}”, which is now {fact.value}."
    row.stale_reason = reason


async def leave_behind(session: AsyncSession, row: DeliverableRow) -> None:
    """After a new version of `row`, the same thing in its other files says what was true before."""
    first = row.same_as or row.id
    others = select(DeliverableRow).where(
        DeliverableRow.id != row.id,
        or_(DeliverableRow.id == first, DeliverableRow.same_as == first),
        DeliverableRow.current_version > 0,
    )
    for other in await session.scalars(others):
        other.stale_reason = f"{row.filename}, the same in another form, was changed after it."


async def link_claims(session: AsyncSession, row: DeliverableRow, numbers: set[int]) -> None:
    """Remember which claims the new version refers to."""
    for claim in await session.scalars(select(ClaimRow).where(ClaimRow.job_id == row.job_id)):
        others = [each for each in claim.deliverable_ids if each != row.id]
        linked = [*others, row.id] if claim.number in numbers else others
        if set(linked) != set(claim.deliverable_ids):
            claim.deliverable_ids = linked


async def _claim(session: AsyncSession, job_id: str, number: int | None) -> str | None:
    if number is None:
        return None
    query = select(ClaimRow.id).where(ClaimRow.job_id == job_id, ClaimRow.number == number)
    claim_id = await session.scalar(query)
    if claim_id is None:
        raise NotFound(f"There is no claim {number}. Record it first.")
    return claim_id
