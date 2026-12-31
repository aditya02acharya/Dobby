"""Keeping what a round ended with, so that it can be opened and gone back to."""

from collections.abc import Iterable
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from pydantic_core import to_jsonable_python
from sqlalchemy import DateTime, inspect, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import EffectiveLimits, Limits, RoundStatus
from dobby.deliverables.present import present
from dobby.store.events import EventLog
from dobby.store.tables import (
    Base,
    CheckRow,
    ChoiceRow,
    ClauseRow,
    ConflictRow,
    FactRow,
    JobBudgetRow,
    JobFileRow,
    JobRow,
    LockedPassageRow,
    QuestionRow,
    RoundRow,
)

_ANSWER = ("answer", "agreed", "answered_by", "answered_at", "replaced_by", "seen_at_step")
_CHOICE = ("job_id", "number", "matter", "claim_number", "question_id", "changed_at")
_MATERIAL = (
    "use", "use_origin", "quotable", "show_secrets", "rules", "rules_read_at",
    "replaced_by", "removed_at",
)  # fmt: skip


async def round_of(session: AsyncSession, job: JobRow) -> RoundRow:
    """The present one. A job that ended before rounds had rows gets one."""
    row = await session.get(RoundRow, (job.id, job.round))
    if row is None:
        row = RoundRow(
            job_id=job.id,
            number=job.round,
            by=job.requested_by,
            opened_at=job.created_at,
            model=job.model,
            review_model=job.review_model,
        )
        session.add(row)
        await session.flush()
    return row


async def close_round(
    session: AsyncSession,
    events: EventLog,
    job: JobRow,
    limits: EffectiveLimits,
    at: datetime,
    *,
    renewed: bool = False,
) -> None:
    """In the transaction of the outcome. `renewed`: the round had ended, and a person changed
    something in it since."""
    row = await round_of(session, job)
    await keep_state(session, job, row)
    row.limits = limits.model_dump(mode="json", include=set(Limits.model_fields))
    if renewed and row.closed_at is not None:
        return
    row.closed_at = at
    if row.status == RoundStatus.OPEN:
        row.status = RoundStatus.DONE
    data = {"number": row.number, "status": row.status}
    await events.append(session, job.id, "round.closed", data)


async def keep_state(session: AsyncSession, job: JobRow, row: RoundRow) -> None:
    """How things stand now, as the end of this round."""
    await session.flush()
    deliverables = await present(session, job.id)
    row.model, row.review_model = job.model, job.review_model
    row.mode, row.rules_version = job.mode, job.rules_version
    row.versions_after = {each.id: each.current_version for each in deliverables}
    clauses = select(ClauseRow).where(ClauseRow.job_id == job.id).order_by(ClauseRow.number)
    row.clauses = _stored(await session.scalars(clauses))
    questions = await session.scalars(select(QuestionRow).where(QuestionRow.job_id == job.id))
    row.answers = {each.id: _values(each, _ANSWER) for each in questions}
    locks = select(LockedPassageRow).where(LockedPassageRow.deliverable_id.in_(row.versions_after))
    row.locks = _stored(await session.scalars(locks.order_by(LockedPassageRow.id)))
    facts = await session.scalars(select(FactRow).where(FactRow.job_id == job.id))
    row.facts = {each.id: each.value for each in facts}
    choices = await session.scalars(select(ChoiceRow).where(ChoiceRow.job_id == job.id))
    row.choices = {each.id: _values(each, _CHOICE) for each in choices}
    materials = await session.scalars(select(JobFileRow).where(JobFileRow.job_id == job.id))
    row.materials = {each.letter: _values(each, _MATERIAL) for each in materials}
    checks = select(CheckRow).where(CheckRow.job_id == job.id).order_by(CheckRow.id)
    row.checks = _stored(await session.scalars(checks))
    conflicts = select(ConflictRow).where(ConflictRow.job_id == job.id)
    row.conflicts = _stored(
        await session.scalars(conflicts.order_by(ConflictRow.created_at, ConflictRow.id))
    )
    budget = await session.get(JobBudgetRow, job.id)
    row.spent_usd = budget.spent_usd - budget.round_from_usd if budget else Decimal(0)
    row.working_seconds = job.working_seconds - job.round_worked_from


def read_back[Row: Base](table: type[Row], stored: dict[str, Any]) -> dict[str, Any]:
    """The values of one stored row, in the types of its columns."""
    values = {}
    for column in inspect(table).columns:
        if column.key not in stored:
            continue  # it is younger than the snapshot
        value = stored[column.key]
        if isinstance(value, str) and isinstance(column.type, DateTime):
            value = datetime.fromisoformat(value)
        elif isinstance(value, str) and issubclass(kind := column.type.python_type, Enum):
            value = kind(value)
        values[column.key] = value
    return values


def _stored(rows: Iterable[Base]) -> list[dict[str, Any]]:
    return [_values(row, [each.key for each in inspect(type(row)).columns]) for row in rows]


def _values(row: Base, names: Iterable[str]) -> dict[str, Any]:
    return to_jsonable_python({name: getattr(row, name) for name in names})
