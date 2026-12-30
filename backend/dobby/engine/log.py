"""The conversation of one agent, exactly as it was sent and received."""

from collections.abc import Iterable, Sequence
from datetime import datetime
from itertools import takewhile
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.core.tokens import message_tokens
from dobby.store.tables import MessageRow, StrandRow, ToolCallRow, ToolCallState

OPEN_CALLS = (ToolCallState.PENDING, ToolCallState.RUNNING)


async def add_message(
    session: AsyncSession,
    strand: StrandRow,
    raw: dict[str, Any],
    *,
    step: int,
    at: datetime,
    model: str = "",
) -> MessageRow:
    """Append to the conversation. The caller holds the job's row, so positions do not collide."""
    last = await session.scalar(
        select(func.max(MessageRow.position)).where(MessageRow.strand_id == strand.id)
    )
    message = MessageRow(
        job_id=strand.job_id,
        strand_id=strand.id,
        position=(last or 0) + 1,
        step=step,
        role=raw["role"],
        raw=raw,
        model=model,
        tokens=message_tokens(raw),
        created_at=at,
    )
    session.add(message)
    await session.flush()
    return message


async def tell(
    session: AsyncSession, strand: StrandRow, text: str, *, step: int, at: datetime
) -> None:
    """Say something to the agent."""
    raw = {"role": "user", "content": text}
    await add_message(session, strand, raw, step=step, at=at)


async def open_calls(session: AsyncSession, strand_id: str) -> list[ToolCallRow]:
    """Calls that have no result in the conversation yet, in the order they were made."""
    answered = select(MessageRow.raw["tool_call_id"].as_string()).where(
        MessageRow.strand_id == strand_id, MessageRow.role == "tool"
    )
    last_turn = (
        select(MessageRow.id)
        .where(MessageRow.strand_id == strand_id, MessageRow.role == "assistant")
        .order_by(MessageRow.position.desc())
        .limit(1)
        .scalar_subquery()
    )
    rows = await session.scalars(
        select(ToolCallRow)
        .where(ToolCallRow.message_id == last_turn, ToolCallRow.call_id.not_in(answered))
        .order_by(ToolCallRow.id)
    )
    return list(rows)


async def silent_turns(session: AsyncSession, strand_id: str, after_step: int) -> int:
    """How many answers in a row, up to the latest, were text without a tool call."""
    raws = await session.scalars(
        select(MessageRow.raw)
        .where(
            MessageRow.strand_id == strand_id,
            MessageRow.role == "assistant",
            MessageRow.step > after_step,
        )
        .order_by(MessageRow.position.desc())
        .limit(10)
    )
    return len(list(takewhile(lambda raw: not raw.get("tool_calls"), raws)))


async def answer_calls(
    session: AsyncSession,
    strand: StrandRow,
    answers: Iterable[tuple[ToolCallRow, str]],
    *,
    step: int,
    at: datetime,
) -> None:
    """Add the results of a turn to the conversation, all at once: a gateway refuses some."""
    for call, text in answers:
        raw = {"role": "tool", "tool_call_id": call.call_id, "content": text}
        await add_message(session, strand, raw, step=step, at=at)


async def supersede(session: AsyncSession, message_ids: Sequence[str]) -> None:
    """Leave these out of the context from now on. They stay stored."""
    await session.execute(
        update(MessageRow).where(MessageRow.id.in_(message_ids)).values(superseded=True)
    )
