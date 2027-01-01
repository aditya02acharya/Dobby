"""The lines of a brief as they stand, and the version that every change to them makes."""

from collections.abc import Collection, Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Brief, Clause, ClauseOrigin, SaidLater, StrandRole
from dobby.store.events import EventLog
from dobby.store.tables import BriefRow, ClauseRow, JobRow, QuestionRow, StrandRow

from .accepted import accept_no_longer


async def read_brief(session: AsyncSession, job_id: str) -> Brief:
    """The newest version's purpose with the lines as they stand. Version 0 is not agreed yet."""
    row = await session.scalar(
        select(BriefRow).where(BriefRow.job_id == job_id).order_by(BriefRow.version.desc()).limit(1)
    )
    clauses = await session.scalars(
        select(ClauseRow).where(ClauseRow.job_id == job_id).order_by(ClauseRow.number)
    )
    brief = Brief(clauses=[Clause.model_validate(clause) for clause in clauses])
    if row is not None:
        brief.version = row.version
        brief.purpose, brief.audience, brief.success = row.purpose, row.audience, row.success
    return brief


async def add_version(
    session: AsyncSession,
    events: EventLog,
    job: JobRow,
    author: str,
    at: datetime,
    note: str,
    data: dict[str, Any],
    *,
    known: bool = False,
) -> Brief:
    """Store the lines as they stand now. `known`: the agent need not be told of the difference."""
    await session.flush()
    brief = await read_brief(session, job.id)
    if known:
        await session.execute(
            update(StrandRow)
            .where(
                StrandRow.job_id == job.id,
                StrandRow.role == StrandRole.LEAD,
                StrandRow.told_brief == brief.version,  # otherwise it still has something to hear
            )
            .values(told_brief=brief.version + 1)
        )
    brief.version += 1
    session.add(_version_row(job.id, brief, author, at, note))
    job.updated_at = at
    data = {"version": brief.version} | data
    await events.append(session, job.id, "brief.changed", data, author)
    return brief


async def say_later(
    session: AsyncSession,
    events: EventLog,
    job: JobRow,
    clause: ClauseRow,
    said: SaidLater,
    by: str,
    at: datetime,
) -> None:
    """An answer about a line stands beside it. The line keeps its text: the words count more, and
    a person can reword it."""
    clause.changed_by = [*clause.changed_by, said.model_dump(mode="json")]
    await accept_no_longer(session, [clause.id])
    data = {"clause_id": clause.id, "number": clause.number, "changes": ["changed by an answer"]}
    note = f"Line {clause.number} changed by an answer."
    await add_version(session, events, job, by, at, note, data)


async def agree_on(
    session: AsyncSession, events: EventLog, job: JobRow, text: str, by: str, at: datetime
) -> None:
    """What somebody says that the result has to be, where no line said it."""
    query = select(func.max(ClauseRow.number)).where(ClauseRow.job_id == job.id)
    number = (await session.scalar(query) or 0) + 1
    clause = ClauseRow(
        job_id=job.id, number=number, text=text, origin=ClauseOrigin.WRITTEN, round=job.round
    )
    session.add(clause)
    await session.flush()
    data = {"clause_id": clause.id, "number": number, "changes": ["added"]}
    await add_version(session, events, job, by, at, f"Line {number} added.", data)


async def points_give_way(session: AsyncSession, clause: ClauseRow, command_id: str) -> None:
    """Whoever said something new about a line is not asked about it any more. Where nothing could
    be assumed, the question stays: only an answer settles that."""
    for point in await points_about(session, clause):
        if point.is_open and not point.is_awaited:
            point.replaced_by = command_id


async def points_stand_again(
    session: AsyncSession, clause: ClauseRow, command_ids: Collection[str]
) -> None:
    """The words that they gave way to were taken back, or do not concern the line."""
    for point in await points_about(session, clause):
        if point.replaced_by in command_ids:
            point.replaced_by = None


async def points_about(session: AsyncSession, clause: ClauseRow) -> Sequence[QuestionRow]:
    query = select(QuestionRow).where(
        QuestionRow.job_id == clause.job_id, QuestionRow.clause_id == clause.id
    )
    return (await session.scalars(query)).all()


async def take_back_lines(
    session: AsyncSession,
    events: EventLog,
    job: JobRow,
    command_ids: Collection[str],
    by: str,
    at: datetime,
) -> None:
    """What was read from instructions that a person took back goes with them. A line that a person
    has agreed to is theirs by now, and stays."""
    query = select(ClauseRow).where(ClauseRow.job_id == job.id).order_by(ClauseRow.number)
    touched = []
    for clause in await session.scalars(query):
        kept = [each for each in clause.changed_by if each["command_id"] not in command_ids]
        was_only_read = clause.origin in (ClauseOrigin.READ, ClauseOrigin.ASSUMED)
        goes = clause.active and was_only_read and clause.command_id in command_ids
        if goes or len(kept) < len(clause.changed_by):
            clause.active, clause.changed_by = clause.active and not goes, kept
            await points_stand_again(session, clause, command_ids)
            touched.append(clause)
    if touched:
        numbers = [each.number for each in touched]
        note = f"Without an instruction that was taken back: lines {', '.join(map(str, numbers))}."
        data = {"clause_id": touched[0].id, "numbers": numbers, "changes": ["taken back"]}
        await add_version(session, events, job, by, at, note, data)


def _version_row(job_id: str, brief: Brief, author: str, at: datetime, note: str) -> BriefRow:
    return BriefRow(
        job_id=job_id,
        version=brief.version,
        purpose=brief.purpose,
        audience=brief.audience,
        success=brief.success,
        clauses=[clause.model_dump(mode="json") for clause in brief.clauses],
        author=author,
        note=note,
        created_at=at,
    )
