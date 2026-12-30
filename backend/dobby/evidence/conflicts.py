"""Disagreements between sources or between files, kept as records of their own.

A report that quietly picks one side reads as more certain than the evidence is. A conflict stays
visible with every position, also after somebody has decided which one the work follows.
"""

from collections.abc import Iterable, Sequence

from sqlalchemy import select

from dobby.contract import Conflict, ConflictPosition
from dobby.core.clock import Clock
from dobby.core.errors import Invalid, NotFound
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import ClaimRow, ConflictRow, SourceRow
from dobby.store.tables.base import JsonDict


class Conflicts:
    def __init__(self, database: Database, events: EventLog, clock: Clock) -> None:
        self._database = database
        self._events = events
        self._clock = clock

    async def record(
        self,
        job_id: str,
        summary: str,
        positions: Sequence[ConflictPosition],
        *,
        by: str,
        claim_numbers: Sequence[int] = (),
        effect: str = "",
    ) -> Conflict:
        """`by` is who found it, and `effect` says how it affects the conclusion.

        Recording the same disagreement again, by its summary, updates it.
        """
        if len(positions) < 2:
            raise Invalid("A disagreement needs at least two positions. Say what each side says.")
        async with self._database.session() as session:
            claims = await session.execute(
                select(ClaimRow.number, ClaimRow.id).where(
                    ClaimRow.job_id == job_id, ClaimRow.number.in_(claim_numbers)
                )
            )
            ids = {row.number: row.id for row in claims}
            if unknown := set(claim_numbers) - set(ids):
                raise NotFound(f"There is no claim {min(unknown)}.")
            named = {each.source_id for each in positions if each.source_id}
            known = set(
                await session.scalars(
                    select(SourceRow.id).where(SourceRow.job_id == job_id, SourceRow.id.in_(named))
                )
            )
            if named - known:
                raise NotFound("A position names a source that this job has not opened.")
            row = await session.scalar(
                select(ConflictRow).where(
                    ConflictRow.job_id == job_id, ConflictRow.summary == summary
                )
            )
            if row is None:
                row = ConflictRow(job_id=job_id, summary=summary, created_at=self._clock.now())
                session.add(row)
            elif _sides(row.positions) != _sides(
                each.model_dump(mode="json") for each in positions
            ):
                # Somebody decided between other positions than these.
                row.resolved, row.settled_by = False, ""
            row.effect = effect or row.effect
            row.positions = [each.model_dump(mode="json") for each in positions]
            row.claim_ids = [ids[number] for number in dict.fromkeys(claim_numbers)]
            row.source_ids = list(dict.fromkeys(p.source_id for p in positions if p.source_id))
            data = {"conflict_id": row.id}
            await self._events.append(session, job_id, "conflict.found", data, by)
            return Conflict.model_validate(row)

    async def resolve(self, job_id: str, conflict_id: str, resolution: str, by: str) -> Conflict:
        """Record which position the work follows and why. The positions stay visible."""
        if not resolution.strip():
            raise Invalid("Say which position the work follows and why.")
        async with self._database.session() as session:
            row = await session.get(ConflictRow, conflict_id)
            if row is None or row.job_id != job_id:
                raise NotFound("There is no such disagreement in this job.")
            row.resolved, row.resolution, row.settled_by = True, resolution.strip(), by
            data = {"conflict_id": row.id, "resolved": True}
            await self._events.append(session, job_id, "conflict.found", data, by)
            return Conflict.model_validate(row)

    async def of_job(self, job_id: str) -> list[Conflict]:
        async with self._database.session() as session:
            rows = await session.scalars(
                select(ConflictRow)
                .where(ConflictRow.job_id == job_id)
                .order_by(ConflictRow.created_at, ConflictRow.id)
            )
            return [Conflict.model_validate(row) for row in rows]


def _sides(positions: Iterable[JsonDict]) -> set[tuple[object, object]]:
    return {(each["value"], each["source_id"]) for each in positions}
