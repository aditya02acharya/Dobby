"""How an assistant ends: with a report in any case, and with nothing it was told lost."""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import StrandRole
from dobby.core.tokens import shorten
from dobby.store.events import EventLog
from dobby.store.tables import (
    ClaimRow,
    MessageRow,
    NoteKind,
    NoteRow,
    StrandRow,
    StrandStatus,
    ToolCallRow,
    ToolCallState,
)
from dobby.tools.base import in_one_line
from dobby.tools.finishing import Submit

from .words import hand_back

_ENDED = (StrandStatus.DONE, StrandStatus.FAILED, StrandStatus.STOPPED)
_MOST = 2_000  # tokens
_SHARES = ((0.6, "What it recorded"), (0.1, "What it opened"), (0.2, "Its notes"))
_LAST_WORDS = 200  # tokens


async def end_assistant(
    session: AsyncSession,
    events: EventLog,
    strand: StrandRow,
    status: StrandStatus,
    *,
    at: datetime,
    report: str = "",
    why: str = "",
    actor: str = "engine",
) -> None:
    """In the caller's transaction, which holds the job's row. Without a report of its own, code
    writes one from what it recorded."""
    await hand_back(session, events, strand)
    reported = bool(report.strip() or await _last_report(session, strand))
    if not report.strip():
        opening = f"This assistant stopped before it could report. {why}".strip()
        report = f"{opening}\n\n{await handover(session, strand)}"
    strand.status, strand.result, strand.activity = status, report, ""
    strand.finished_at = at
    data = {"strand_id": strand.id, "title": strand.title, "status": status, "reported": reported}
    await events.append(session, strand.job_id, "strand.finished", data, actor)


async def _last_report(session: AsyncSession, strand: StrandRow) -> str:
    report = await session.scalar(
        select(ToolCallRow.data["report"].astext)
        .where(
            ToolCallRow.strand_id == strand.id,
            ToolCallRow.state == ToolCallState.DONE,
            ToolCallRow.tool == Submit.name,
        )
        .order_by(ToolCallRow.number.desc())
        .limit(1)
    )
    return (report or "").strip()


async def handover(session: AsyncSession, strand: StrandRow) -> str:
    """What an assistant leaves behind, by code: its last report, or else what it recorded."""
    if report := await _last_report(session, strand):
        return report
    calls = list(
        await session.scalars(
            select(ToolCallRow)
            .where(ToolCallRow.strand_id == strand.id, ToolCallRow.state == ToolCallState.DONE)
            .order_by(ToolCallRow.number)
        )
    )
    claims = await session.scalars(
        select(ClaimRow).where(ClaimRow.strand_id == strand.id).order_by(ClaimRow.number)
    )
    notes = await session.scalars(
        select(NoteRow)
        .where(NoteRow.strand_id == strand.id, NoteRow.kind == NoteKind.RUNNING)
        .order_by(NoteRow.created_at, NoteRow.id)
    )
    parts = (
        [f"{claim.text} [^c{claim.number}]" for claim in claims],
        _opened(calls),
        [note.text for note in notes],
    )
    said = [
        f"{title}:\n{_lines(lines, int(_MOST * share))}"
        for (share, title), lines in zip(_SHARES, parts, strict=True)
        if lines
    ]
    if last := await _last_words(session, strand):
        said.append(f"Its last words: {shorten(last, _LAST_WORDS, ' […]')}")
    return "\n\n".join(said) or "It had found nothing yet."


def _opened(calls: Sequence[ToolCallRow]) -> list[str]:
    titles = {
        call.data["source"]: in_one_line(str(call.data.get("title", "")))
        for call in calls
        if isinstance(call.data.get("source"), int) and call.data.get("title")
    }
    return [f"[source {number}] “{title}”" for number, title in sorted(titles.items())]


def _lines(lines: Sequence[str], tokens: int) -> str:
    return shorten("\n".join(f"- {line}" for line in lines), tokens, "\n[There is more.]")


async def _last_words(session: AsyncSession, strand: StrandRow) -> str:
    raws = await session.scalars(
        select(MessageRow.raw)
        .where(MessageRow.strand_id == strand.id, MessageRow.role == "assistant")
        .order_by(MessageRow.position.desc())
        .limit(5)
    )
    texts = (raw["content"] for raw in raws if isinstance(raw.get("content"), str))
    return next((text.strip() for text in texts if text.strip()), "")


async def engaged_in_round(session: AsyncSession, job_id: str, number: int) -> list[StrandRow]:
    """Every assistant of this round, in the order in which they were engaged."""
    rows = await session.scalars(
        select(StrandRow)
        .where(
            StrandRow.job_id == job_id,
            StrandRow.role == StrandRole.ASSISTANT,
            StrandRow.round == number,
        )
        .order_by(StrandRow.created_at, StrandRow.id)
    )
    return list(rows)


async def ended_in_round(session: AsyncSession, job_id: str, number: int) -> list[StrandRow]:
    """Those that have a report."""
    engaged = await engaged_in_round(session, job_id, number)
    return [each for each in engaged if each.status in _ENDED]


async def not_given(session: AsyncSession, job_id: str, number: int) -> list[StrandRow]:
    """Those whose reports the lead does not have."""
    ended = await ended_in_round(session, job_id, number)
    return [each for each in ended if each.given_at_step is None]


async def mark_given(session: AsyncSession, strand_ids: Sequence[str], step: int) -> None:
    """In the transaction that stores the result or the message with these reports in it."""
    await session.execute(
        update(StrandRow).where(StrandRow.id.in_(strand_ids)).values(given_at_step=step)
    )
