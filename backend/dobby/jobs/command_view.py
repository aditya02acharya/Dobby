"""Instructions as people see them: what each still counts for, and which agents have read it."""

from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Command, ReadBy
from dobby.sources.said import is_put_together
from dobby.store.tables import ClauseRow, CommandRow, EventRow, StrandRow

from .instructions import lines_of, standing


async def commands_of(session: AsyncSession, job_id: str) -> list[Command]:
    """All of a job, in the order they came."""
    rows = await session.scalars(
        select(CommandRow)
        .where(CommandRow.job_id == job_id)
        .order_by(CommandRow.at, CommandRow.number)
    )
    clauses = await session.scalars(
        select(ClauseRow).where(ClauseRow.job_id == job_id).order_by(ClauseRow.number)
    )
    lines = clauses.all()
    read, returned = await _readers(session, job_id)
    return [
        Command.model_validate(row).model_copy(
            update={
                "put_together": is_put_together(row),
                "standing": standing(row, lines),
                "lines": lines_of(row, lines),
                "read_by": read[row.id],
                "handed_back": returned[row.id],
            }
        )
        for row in rows
    ]


async def command_of(session: AsyncSession, row: CommandRow) -> Command:
    return next(each for each in await commands_of(session, row.job_id) if each.id == row.id)


async def _readers(
    session: AsyncSession, job_id: str
) -> tuple[dict[str, list[ReadBy]], dict[str, list[str]]]:
    """By instruction: who has answered with it in view, and who ended before that."""
    names = dict(
        (
            await session.execute(
                select(StrandRow.id, StrandRow.title).where(StrandRow.job_id == job_id)
            )
        ).all()
    )
    events = await session.scalars(
        select(EventRow)
        .where(EventRow.job_id == job_id, EventRow.type.in_(("strand.read", "strand.returned")))
        .order_by(EventRow.seq)
    )
    read: dict[str, list[ReadBy]] = defaultdict(list)
    returned: dict[str, list[str]] = defaultdict(list)
    for event in events:
        strand_id, command_id = event.data["strand_id"], event.data["command_id"]
        name = names.get(strand_id, "")
        if event.type == "strand.returned":
            returned[command_id].append(name)
        else:
            read[command_id].append(ReadBy(strand_id=strand_id, name=name, step=event.data["step"]))
    return read, returned
