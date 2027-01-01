"""What a job has recorded, one line for each entry: for `recall`, and for what an agent starts
from. The newest come first in a list.
"""

from collections.abc import Awaitable, Callable, Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.actions.records import is_by_limits
from dobby.contract import ActionStatus, CheckStatus, StrandRole
from dobby.sources.coverage import readings
from dobby.store.tables import (
    ActionRow,
    CheckRow,
    ClaimRow,
    CommandRow,
    ConflictRow,
    DecisionRow,
    DeliverableRow,
    FactRow,
    JobRow,
    NoteRow,
    OutcomeRow,
    RoundRow,
    SourceRow,
    StrandRow,
)

from .base import ToolContext, in_one_line
from .files import file_line
from .workspace import given_items

_LONGEST_LINE = 500  # characters of one decision or its reason


async def listed(session: AsyncSession, ctx: ToolContext, name: str) -> str | None:
    """None when there is no list of this name."""
    make = _LISTS.get(name)
    if make is None:
        return None
    return "\n".join(reversed(await make(session, ctx))) or f"No {name} yet."


async def _claims(session: AsyncSession, ctx: ToolContext) -> list[str]:
    return [claim_line(row) for row in await _rows(session, ctx, ClaimRow, ClaimRow.number)]


async def _facts(session: AsyncSession, ctx: ToolContext) -> list[str]:
    return [fact_line(row) for row in await _rows(session, ctx, FactRow, FactRow.key.desc())]


async def _conflicts(session: AsyncSession, ctx: ToolContext) -> list[str]:
    rows = await _rows(session, ctx, ConflictRow, ConflictRow.created_at)
    return [f"{conflict_line(row)}{' Settled.' if row.resolved else ''}" for row in rows]


async def _checks(session: AsyncSession, ctx: ToolContext) -> list[str]:
    rows = await _rows(session, ctx, CheckRow, CheckRow.created_at, CheckRow.id)
    files = await _rows(session, ctx, DeliverableRow, DeliverableRow.created_at)
    now = {file.id: file.current_version for file in files}

    def about(row: CheckRow) -> str:
        """The row keeps its status until the checks are planned again."""
        if not row.version:
            return ""
        newer = now.get(row.deliverable_id or "", row.version)
        later = f"; version {newer} is not checked yet" if newer != row.version else ""
        return f", of version {row.version}{later}"

    return [
        f"- {row.name}, {row.status.replace('_', ' ')}{about(row)}: "
        f"{in_one_line(row.summary, _LONGEST_LINE)}"
        for row in rows
        if row.status != CheckStatus.NOT_RUN
    ]


async def _instructions(session: AsyncSession, ctx: ToolContext) -> list[str]:
    rows = await _rows(session, ctx, CommandRow, CommandRow.number)
    return [instruction_line(row) for row in rows if row.text and may_read(ctx, row)]


async def _reports(session: AsyncSession, ctx: ToolContext) -> list[str]:
    if ctx.role != StrandRole.LEAD:
        return []
    rows = await _rows(session, ctx, StrandRow, StrandRow.created_at, StrandRow.id)
    return [
        f"- {row.id} {in_one_line(row.title)}, round {row.round}, {len(row.result):,} characters"
        for row in rows
        if row.result
    ]


async def _notes(session: AsyncSession, ctx: ToolContext) -> list[str]:
    rows = await _rows(session, ctx, NoteRow, NoteRow.created_at, NoteRow.id)
    return [f"- {row.text}" for row in rows if row.strand_id == ctx.strand_id]


async def _rounds(session: AsyncSession, ctx: ToolContext) -> list[str]:
    outcomes = {row.round: row for row in await _rows(session, ctx, OutcomeRow, OutcomeRow.round)}
    lines = []
    for row in await _rows(session, ctx, RoundRow, RoundRow.number):
        outcome = outcomes.get(row.number)
        ended = f"ended {outcome.status}: {outcome.headline}" if outcome else "under way"
        lines.append(f"- Round {row.number}, from step {row.first_step}, {ended}")
    return lines


async def _decisions(session: AsyncSession, ctx: ToolContext) -> list[str]:
    rows = await _rows(session, ctx, DecisionRow, DecisionRow.at)
    return [f"- {decision_line(row)}" for row in rows]


async def _actions(session: AsyncSession, ctx: ToolContext) -> list[str]:
    rows = await _rows(session, ctx, ActionRow, ActionRow.proposed_at)
    return [f"- {action_line(row)}" for row in rows]


async def _sources(session: AsyncSession, ctx: ToolContext) -> list[str]:
    rows = await _rows(session, ctx, SourceRow, SourceRow.number)
    return [f"[source {row.number}] “{in_one_line(row.title)}”" for row in rows]


async def _request(session: AsyncSession, ctx: ToolContext) -> list[str]:
    job = await session.get(JobRow, ctx.job_id)
    return [job.request] if job else []


async def _files(session: AsyncSession, ctx: ToolContext) -> list[str]:
    items = await given_items(session, ctx)
    read = await readings(session, ctx.job_id, items)
    return [file_line(item, read[item.letter].coverage) for item in items][::-1]


type _List = Callable[[AsyncSession, ToolContext], Awaitable[list[str]]]
_LISTS: dict[str, _List] = {
    "claims": _claims, "facts": _facts, "conflicts": _conflicts, "checks": _checks,
    "instructions": _instructions, "reports": _reports, "notes": _notes, "rounds": _rounds,
    "decisions": _decisions, "actions": _actions, "sources": _sources, "request": _request,
    "files": _files,
}  # fmt: skip
NAMES = tuple(_LISTS)


async def _rows[T](
    session: AsyncSession, ctx: ToolContext, table: type[T], *order: object
) -> Sequence[T]:
    query = select(table).where(table.job_id == ctx.job_id).order_by(*order)  # ty: ignore
    return (await session.scalars(query)).all()


# --- one entry in one line ----------------------------------------------------------------------


def may_read(ctx: ToolContext, command: CommandRow) -> bool:
    """What was said to one assistant alone is for it and for the lead."""
    return ctx.role == StrandRole.LEAD or command.strand_id in (None, ctx.strand_id)


def instruction_line(row: CommandRow) -> str:
    state = " (the brief covers it)" if row.covered_by else ""
    if row.withdrawn_at:
        state = " (taken back)"
    return f"- i{row.number}, {row.by}, round {row.round}{state}: {row.text}"


def claim_line(row: ClaimRow) -> str:
    return f"- {row.text} [^c{row.number}]"


def fact_line(row: FactRow) -> str:
    return f"- {f'{row.key}: {row.value} {row.unit}'.strip()}"


def conflict_line(row: ConflictRow) -> str:
    return f"- {in_one_line(row.summary, _LONGEST_LINE)}"


def decision_line(row: DecisionRow) -> str:
    because = f" Because: {in_one_line(row.rationale, _LONGEST_LINE)}" if row.rationale else ""
    return f"{in_one_line(row.text, _LONGEST_LINE)}{because} ({row.by})"


def action_line(row: ActionRow) -> str:
    """With what whoever refused it said. Later rounds have only this line to know it from. The
    limits can have changed since, so their reason is not repeated."""
    line = f"{in_one_line(row.title)} to {in_one_line(row.destination)}: {row.status}"
    if row.status != ActionStatus.DENIED or not row.guidance or is_by_limits(row):
        return line
    return f"{line}. {row.decided_by} said: {in_one_line(row.guidance, _LONGEST_LINE)}"
