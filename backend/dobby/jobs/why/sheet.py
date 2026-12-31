"""The records of a job, with what every kind of answer says in the same words."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.checks.records import JobRecords
from dobby.checks.words import quoted
from dobby.contract import Check, Effect, Guess, SpendPurpose, WhyRest
from dobby.store.job_state import NEXT_RUN
from dobby.store.tables import EventRow, StrandRow

IF_WRONG = {
    Effect.RECIPIENT: "It changes who gets this.",
    Effect.COST: "It changes what this costs.",
    Effect.RESULT: "The result changes.",
    Effect.LITTLE: "Only a detail changes.",
}
NOBODY = "No. Nobody has confirmed it."
NOT_PEOPLE = frozenset({"agent", "engine", "system", "reviewer", "worker", "gateway", NEXT_RUN, ""})
_AT_WORK = (SpendPurpose.TRIAGE, SpendPurpose.WORK, SpendPurpose.DELEGATED, SpendPurpose.CLOSING)


@dataclass(frozen=True)
class Sheet:
    session: AsyncSession
    records: JobRecords
    checks: Sequence[Check]  # as they stand now
    guesses: Sequence[Guess]  # that nobody has confirmed
    strands: Mapping[str, StrandRow]
    materials: Mapping[str, str]  # letter to name, also of what was taken away
    names: Mapping[str, str]  # of models, by their ref
    zone: ZoneInfo

    @property
    def job_id(self) -> str:
        return self.records.job.id

    def model(self, ref: str) -> str:
        return self.names.get(ref) or ref.rsplit("/", 1)[-1]

    def reviewer(self, ref: str, *, same: bool) -> str:
        return f"{self.model(ref)}, which also did the work" if same else self.model(ref)

    async def dobby(self, strand_id: str | None = None, before: int | None = None) -> str:
        """With the model that was at work at that moment, which may have been changed since."""
        called = EventRow.data["model"].astext
        query = (
            select(called)
            .where(EventRow.job_id == self.job_id, EventRow.type == "model.called")
            .where(EventRow.data["purpose"].astext.in_(_AT_WORK))
            .order_by(EventRow.seq.desc())
            .limit(1)
        )
        if before is not None:
            query = query.where(EventRow.seq < before)
        if strand_id:
            query = query.where(EventRow.data["strand_id"].astext == strand_id)
        strand = self.strands.get(strand_id or "")
        fallback = strand.model if strand else self.records.job.model
        return f"Dobby, with {self.model(await self.session.scalar(query) or fallback)}"

    async def moment(
        self, kind: str, key: str, value: str, *, last: bool = False, changes: Sequence[str] = ()
    ) -> EventRow | None:
        """The first or last event of this kind that names this record, and one of `changes`."""
        query = select(EventRow).where(
            EventRow.job_id == self.job_id,
            EventRow.type == kind,
            EventRow.data[key].astext == value,
        )
        if changes:
            query = query.where(or_(*(EventRow.data["changes"].contains([c]) for c in changes)))
        order = EventRow.seq.desc() if last else EventRow.seq
        return await self.session.scalar(query.order_by(order).limit(1))

    async def limit_changed(self, field: str) -> EventRow | None:
        """When a person last changed it."""
        return await self.session.scalar(
            select(EventRow)
            .where(EventRow.job_id == self.job_id, EventRow.type == "limits.changed")
            .where(EventRow.data["changes"].contains([{"field": field}]))
            .where(EventRow.actor.not_in(NOT_PEOPLE))
            .order_by(EventRow.seq.desc())
            .limit(1)
        )

    def guess(self, ref: str) -> Guess | None:
        return next((each for each in self.guesses if each.ref == ref), None)

    def day(self, at: datetime) -> str:
        """The year only when it is another one than that of the job."""
        there, begun = at.astimezone(self.zone), self.records.job.created_at.astimezone(self.zone)
        return f"{there.day} {there:%B}" + ("" if there.year == begun.year else f" {there.year}")

    def request(self) -> WhyRest:
        return WhyRest(text=quoted(self.records.job.request, most=400))
