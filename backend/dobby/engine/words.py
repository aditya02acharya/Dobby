"""What is said to an assistant at work: sent as an event, and read between two of its steps.

Its conversation notes up to which event it has read, `StrandRow.told_seq`, in the transaction that
adds the words. So a word is read once, whatever crashes, and never between a call and its result.
Only `strand.read` says that it was read: the agent has answered with it before it.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.store.events import EventLog
from dobby.store.tables import ClauseRow, CommandRow, EventRow, MessageKind, StrandRow

from . import wording
from .log import tell


async def send_word(
    session: AsyncSession, events: EventLog, strand: StrandRow, *, sender: str, **word: str | int
) -> None:
    """`word` has a `command_id` or a `text`. `sender` is "person" or "lead"."""
    data = {"strand_id": strand.id, "from": sender} | word
    await events.append(session, strand.job_id, "strand.told", data)


async def unread(session: AsyncSession, strand: StrandRow) -> list[EventRow]:
    """From the rows and not from `EventLog.read`, which stops at what is settled."""
    return await _told(session, strand, EventRow.seq > strand.told_seq)


async def read_words(session: AsyncSession, strand: StrandRow, *, step: int, now: datetime) -> bool:
    """Add what is unread to the conversation. The caller holds the job's row, and no call of this
    agent waits for its result."""
    words = await unread(session, strand)
    if not words:
        return False
    text = "\n\n".join([await _in_words(session, strand, word) for word in words])
    await tell(session, strand, text, MessageKind.WORD, step=step, at=now)
    strand.told_seq = words[-1].seq
    return True


async def note_read(
    session: AsyncSession, events: EventLog, strand: StrandRow, *, step: int
) -> None:
    """This agent has answered. What stood in its conversation then counts as read."""
    known = {
        event.data["command_id"] for event in await session.scalars(_about(strand, "strand.read"))
    }
    for word in await _told(session, strand, EventRow.seq <= strand.told_seq):
        command_id = word.data.get("command_id")
        if command_id is None or command_id in known:
            continue
        known.add(command_id)
        data = {"strand_id": strand.id, "command_id": command_id, "step": step}
        await events.append(session, strand.job_id, "strand.read", data)
        command = await session.get(CommandRow, command_id)
        if command is not None and command.strand_id == strand.id:
            command.seen_at_step = step


async def hand_back(session: AsyncSession, events: EventLog, strand: StrandRow) -> None:
    """It ends, and will not read these any more. The lead is told of those that people said."""
    words = await unread(session, strand)
    for word in words:
        command = await session.get(CommandRow, word.data.get("command_id") or "")
        if command is not None:
            data = {"strand_id": strand.id, "command_id": command.id}
            await events.append(session, strand.job_id, "strand.returned", data, command.by)
    if words:
        strand.told_seq = words[-1].seq


async def _told(
    session: AsyncSession, strand: StrandRow, when: ColumnElement[bool]
) -> list[EventRow]:
    query = _about(strand, "strand.told").where(when).order_by(EventRow.seq)
    return list(await session.scalars(query))


def _about(strand: StrandRow, kind: str) -> Any:
    return select(EventRow).where(
        EventRow.job_id == strand.job_id,
        EventRow.type == kind,
        EventRow.data["strand_id"].astext == strand.id,
    )


async def _in_words(session: AsyncSession, strand: StrandRow, word: EventRow) -> str:
    text = word.data.get("text", "")
    if command_id := word.data.get("command_id"):
        command = await session.get_one(CommandRow, command_id)
        clauses = await session.scalars(select(ClauseRow).where(ClauseRow.job_id == strand.job_id))
        said = wording.instruction(command, clauses.all())
        to = "you alone" if command.strand_id else "everybody at work on this job"
        return f"While you worked, a person said this to {to}.\n{said}"
    if word.data["from"] == "lead":
        return f"The agent that leads this job says: {text}"
    return text
