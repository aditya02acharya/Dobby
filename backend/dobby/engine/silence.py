"""An agent that answers in words and calls no tool, though only tools change anything."""

import re
from itertools import takewhile
from pathlib import PurePosixPath

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Deliverable
from dobby.deliverables.locks import LockedPassageMissing
from dobby.store.tables import MessageKind, MessageRow, StrandRow, ToolCallRow, ToolCallState
from dobby.tools.writing import EditDeliverable, WriteDeliverable

from .kit import Hold
from .log import tell

LEAST_TEXT = 200  # characters; a shorter text is a remark and not a result
MOST_SILENT = 2  # turns without a tool call before the work is taken as handed in
TEXT_FILES = (".md", ".txt")
_TELLING = re.compile(r"\w{5,}|\d+")
_FIGURE = re.compile(r"\d+")
_LITTLE = re.compile(r"\b[^\W\d_]{1,4}\b")  # "the", "is", "of": shared within one language
_WRITING = (WriteDeliverable.name, EditDeliverable.name)


async def silent_turns(session: AsyncSession, strand_id: str, after_step: int = 0) -> int:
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


async def remind(
    hold: Hold, session: AsyncSession, strand: StrandRow, prompt: str, *, step: int
) -> None:
    """Say what the prompt `cut_off`, `nudge`, `wrap_up` or `write_down` says."""
    text = hold.kit.prompts.render(prompt, model=strand.model).text
    await tell(session, strand, text, MessageKind.REMINDER, step=step, at=hold.kit.clock.now())


async def keep_text(hold: Hold, text: str) -> bool:
    """Store what the agent wrote as the one text file that is still empty."""
    empty = [each for each in await _texts(hold) if not each.current_version]
    if len(empty) != 1:
        return False
    await hold.kit.deliverables.write(hold.job_id, empty[0].id, text.strip().encode())
    return True


async def keep_better_text(hold: Hold, text: str, *, again: bool) -> bool:
    """The next version of an answer that the agent gave in plain text, as it does again when it is
    sent back to correct it. Whoever has used a tool to write only talks about the work here.

    `again` says that it was reminded and gave no tool call once more: then a text of the same size
    and with the same figures is the answer too when it is in another language."""
    texts, text = await _texts(hold), text.strip()
    async with hold.kit.database.session() as session:
        with_a_tool = await session.scalar(
            select(ToolCallRow.id)
            .where(
                ToolCallRow.job_id == hold.job_id,
                ToolCallRow.tool.in_(_WRITING),
                ToolCallRow.state == ToolCallState.DONE,
            )
            .limit(1)
        )
    if len(texts) != 1 or with_a_tool or not texts[0].current_version:
        return False
    [answer] = texts
    before = await hold.kit.deliverables.text(hold.job_id, answer.id, answer.current_version)
    is_answer = _is_same_answer(before, text) or (again and _may_be_translated(before, text))
    if text == before.strip() or not is_answer:
        return False  # such as "I have looked at it again, and it is right as it stands"
    try:
        await hold.kit.deliverables.write(hold.job_id, answer.id, text.encode())
    except LockedPassageMissing:
        return False  # the reminder follows, and the passages stand in what sent it back
    return True


def _is_same_answer(before: str, after: str) -> bool:
    """Whether half of the longer words and figures of the first are in the second too."""
    then, now = (set(_TELLING.findall(each.casefold())) for each in (before, after))
    return 2 * len(then & now) >= len(then)


def _may_be_translated(before: str, after: str) -> bool:
    if len(after) < LEAST_TEXT or not len(before) / 2 <= len(after) <= 2 * len(before):
        return False  # a remark about the work
    then, now = (set(_FIGURE.findall(each)) for each in (before, after))
    if not then or 2 * len(then & now) < len(then):
        return False
    # Without names, which are the same in every language.
    then, now = ({w for w in _LITTLE.findall(each) if w.islower()} for each in (before, after))
    return 3 * len(then & now) < min(len(then), len(now)) or not (then and now)


async def _texts(hold: Hold) -> list[Deliverable]:
    return [
        each
        for each in await hold.kit.deliverables.of_job(hold.job_id)
        if PurePosixPath(each.filename).suffix in TEXT_FILES
    ]
