"""Making a long conversation short: a summary of its older part, or a fresh start."""

import logging
from collections.abc import Iterable, Sequence

from sqlalchemy import select

from dobby.contract import SpendPurpose
from dobby.core.tokens import shorten, text_tokens
from dobby.gateway.errors import InvalidAnswer, ModelError
from dobby.gateway.types import Finish, ModelCall
from dobby.prompts.schemas import Handoff
from dobby.store.tables import MessageRow, NoteKind, NoteRow, StrandRow

from .context import StoredMessage, recent_start
from .handover import mark_given
from .kit import UNKNOWN_WINDOW, Hold
from .log import supersede

log = logging.getLogger(__name__)

_WORDS = 900
_WORDS_SHARE = 0.05  # words per token of the agent's window, so that a small one is not filled
_LOG_SHARE = 0.6  # of the window, for the log that is shortened
_LONGEST_ENTRY = 4_000  # tokens; less when there are many


async def summarise(hold: Hold, strand: StrandRow) -> bool:
    """Replace the older messages with a summary. False when there was nothing to replace."""
    messages = await _current(hold, strand)
    older = messages[: recent_start([StoredMessage(row.raw) for row in messages])]
    if not older:
        return False
    earlier = await _earlier(hold, strand)
    window = (await hold.model(strand.model)).context_tokens or UNKNOWN_WINDOW
    words = min(_WORDS, int(window * _WORDS_SHARE))
    try:
        summary = await _summary(hold, strand, _as_log(earlier, older, _room(window)), words)
    except ModelError as error:
        # The builder shortens on its own when it has to, so the work can go on without this.
        log.warning("Could not summarise the messages of %s: %s", strand.id, error.message)
        return False
    text = f"What happened before, shortened:\n{summary}"
    await _replace(hold, strand, older, NoteKind.SUMMARY, text)
    return True


async def _summary(hold: Hold, strand: StrandRow, entries: str, words: int) -> str:
    prompt = hold.kit.prompts.render(
        "summarise", model=strand.model, messages=entries, words=str(words)
    )
    turn = await hold.kit.models.complete(
        ModelCall(
            model_ref=strand.model,
            system=prompt.text,
            messages=prompt.messages(),
            purpose=SpendPurpose.SUMMARY,
            job_id=hold.job_id,
            strand_id=strand.id,
            max_output=words * 4,
        )
    )
    if turn.finish != Finish.STOP or not turn.text.strip():
        raise InvalidAnswer("The summary is missing or cut off.", reason=turn.finish)
    return turn.text.strip()


async def start_afresh(hold: Hold, strand: StrandRow, obstacle: str) -> None:
    """Forget the conversation, except for what a new agent needs to know."""
    messages = await _current(hold, strand)
    earlier = await _earlier(hold, strand)
    window = (await hold.model(strand.model)).context_tokens or UNKNOWN_WINDOW
    try:
        entries = _as_log(earlier, messages, _room(window))
        text = _handover(await _handoff(hold, strand, entries, obstacle))
    except ModelError:
        text = f"Earlier attempts got stuck and were set aside. {obstacle}"
    await _replace(hold, strand, messages, NoteKind.HANDOFF, text)


async def start_from(hold: Hold, strand: StrandRow, text: str, given: Sequence[str]) -> None:
    """Forget the conversation for a text made by code. `given`: assistants with their reports in
    it, which the agent has from then on."""
    messages = await _current(hold, strand)
    await _replace(hold, strand, messages, NoteKind.HANDOFF, text, given)


async def _handoff(hold: Hold, strand: StrandRow, entries: str, obstacle: str) -> Handoff:
    prompt = hold.kit.prompts.render(
        "handoff", model=strand.model, obstacle=obstacle, messages=entries
    )
    call = ModelCall(
        model_ref=strand.model,
        system=prompt.text,
        messages=prompt.messages(),
        purpose=SpendPurpose.SUMMARY,
        job_id=hold.job_id,
        strand_id=strand.id,
    )
    return await hold.kit.models.structured(call, Handoff)


def _room(window: int) -> int:
    return int(window * _LOG_SHARE)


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
    hold: Hold,
    strand: StrandRow,
    messages: Sequence[MessageRow],
    kind: NoteKind,
    text: str,
    given: Sequence[str] = (),
) -> None:
    async with hold.write() as (session, job):
        await mark_given(session, given, job.step)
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
