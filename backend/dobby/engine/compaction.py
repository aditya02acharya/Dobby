"""Making a long conversation short: a summary of its older part, or a fresh start."""

import logging
from collections.abc import Iterable, Sequence

from sqlalchemy import select

from dobby.contract import SpendPurpose
from dobby.core.tokens import shorten, text_tokens
from dobby.gateway.errors import InvalidAnswer
from dobby.gateway.types import Finish, ModelCall
from dobby.prompts.schemas import Handoff
from dobby.store.tables import MessageRow, NoteKind, NoteRow, StrandRow

from .context import StoredMessage, recent_start
from .kit import Hold, helper_model
from .log import supersede

log = logging.getLogger(__name__)

_WORDS = 900
_LOG_SHARE = 0.6  # of the helper's window, for the log it shortens
_LONGEST_ENTRY = 4_000  # tokens; less when there are many


async def summarise(hold: Hold, strand: StrandRow) -> bool:
    """Replace the older messages with a summary. False when there was nothing to replace."""
    messages = await _current(hold, strand)
    older = messages[: recent_start([StoredMessage(row.raw) for row in messages])]
    if not older:
        return False
    model, window = await helper_model(hold, strand.model)
    earlier = await _earlier(hold, strand)
    prompt = hold.kit.prompts.render(
        "summarise",
        model=model,
        messages=_as_log(earlier, older, int(window * _LOG_SHARE)),
        words=str(_WORDS),
    )
    turn = await hold.kit.models.complete(
        ModelCall(
            model_ref=model,
            system=prompt.text,
            messages=prompt.messages(),
            purpose=SpendPurpose.SUMMARY,
            job_id=hold.job_id,
            strand_id=strand.id,
            max_output=_WORDS * 4,
        )
    )
    if turn.finish != Finish.STOP or not turn.text.strip():
        # The builder shortens on its own when it has to, so the work can go on without this.
        log.warning("The older messages of %s could not be summarised", strand.id)
        return False
    text = f"What happened before, shortened:\n{turn.text.strip()}"
    await _replace(hold, strand, older, NoteKind.SUMMARY, text)
    return True


async def start_afresh(hold: Hold, strand: StrandRow, obstacle: str) -> None:
    """Forget the conversation, except for what a new agent needs to know."""
    messages = await _current(hold, strand)
    model, window = await helper_model(hold, strand.model)
    entries = _as_log(await _earlier(hold, strand), messages, int(window * _LOG_SHARE))
    prompt = hold.kit.prompts.render("handoff", model=model, obstacle=obstacle, messages=entries)
    call = ModelCall(
        model_ref=model,
        system=prompt.text,
        messages=prompt.messages(),
        purpose=SpendPurpose.SUMMARY,
        job_id=hold.job_id,
        strand_id=strand.id,
    )
    try:
        text = _handover(await hold.kit.models.structured(call, Handoff))
    except InvalidAnswer:
        text = f"Earlier attempts got stuck and were set aside. {obstacle}"
    await _replace(hold, strand, messages, NoteKind.HANDOFF, text)


def _handover(handoff: Handoff) -> str:
    parts = ["You take over this job after earlier attempts got stuck. What is known:"]
    for title, lines in (
        ("Established", handoff.established),
        ("Finished", handoff.finished),
        ("Tried without success; do not repeat", handoff.tried),
        ("Still to do", handoff.remaining),
    ):
        if lines:
            parts.append("\n".join([f"{title}:", *(f"- {line}" for line in lines)]))
    parts.append(f"Start with: {handoff.next_step}")
    return "\n\n".join(parts)


async def _current(hold: Hold, strand: StrandRow) -> list[MessageRow]:
    async with hold.kit.database.session() as session:
        rows = await session.scalars(
            select(MessageRow)
            .where(MessageRow.strand_id == strand.id, MessageRow.superseded.is_(False))
            .order_by(MessageRow.position)
        )
        return list(rows)


async def _earlier(hold: Hold, strand: StrandRow) -> str:
    async with hold.kit.database.session() as session:
        text = await session.scalar(
            select(NoteRow.text)
            .where(NoteRow.strand_id == strand.id, NoteRow.kind != NoteKind.RUNNING)
            .order_by(NoteRow.created_at.desc(), NoteRow.id.desc())
            .limit(1)
        )
    return text or ""


async def _replace(
    hold: Hold, strand: StrandRow, messages: Sequence[MessageRow], kind: NoteKind, text: str
) -> None:
    async with hold.write() as (session, _):
        session.add(
            NoteRow(
                job_id=hold.job_id,
                strand_id=strand.id,
                kind=kind,
                text=text,
                through_position=messages[-1].position if messages else None,
                created_at=hold.kit.clock.now(),
            )
        )
        await supersede(session, [message.id for message in messages])


def _as_log(earlier: str, messages: Sequence[MessageRow], room: int) -> str:
    """Every message in a line or more, each cut to an equal share when there are too many."""
    entries = [earlier] if earlier else []
    entries += [entry for message in messages if (entry := _entry(message))]
    share = _LONGEST_ENTRY
    while share > 60 and sum(min(text_tokens(entry), share) for entry in entries) > room:
        share = int(share * 0.7)
    return "\n\n".join(shorten(entry, share, " […]") for entry in entries)


def _entry(message: MessageRow) -> str:
    raw = message.raw
    text = raw.get("content") if isinstance(raw.get("content"), str) else ""
    match message.role:
        case "assistant":
            return "\n".join(filter(None, [f"Agent: {text}" if text else "", *_calls(raw)]))
        case "tool":
            return f"Result: {text}"
    return f"Told to the agent: {text}"


def _calls(raw: dict) -> Iterable[str]:
    for call in raw.get("tool_calls") or []:
        function = call.get("function", {})
        yield f"Agent called {function.get('name')} with {function.get('arguments')}"
