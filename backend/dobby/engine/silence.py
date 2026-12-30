"""An agent that answers in words and calls no tool, though only tools change anything."""

from itertools import takewhile
from pathlib import PurePosixPath

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.store.tables import MessageKind, MessageRow, StrandRow

from .kit import Hold
from .log import tell

LEAST_TEXT = 200  # characters; a shorter text is a remark and not a result
MOST_SILENT = 2  # turns without a tool call before the work is taken as handed in
TEXT_FILES = (".md", ".txt")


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
    """Say what the prompt `cut_off`, `nudge` or `wrap_up` says."""
    text = hold.kit.prompts.render(prompt, model=strand.model).text
    await tell(session, strand, text, MessageKind.REMINDER, step=step, at=hold.kit.clock.now())


async def keep_text(hold: Hold, text: str) -> bool:
    """Store what the agent wrote as the one text file that is still empty."""
    empty = [
        each
        for each in await hold.kit.deliverables.of_job(hold.job_id)
        if not each.current_version and PurePosixPath(each.filename).suffix in TEXT_FILES
    ]
    if len(empty) != 1:
        return False
    await hold.kit.deliverables.write(hold.job_id, empty[0].id, text.strip().encode())
    return True
