"""What the agent writes down itself of steps that are about to leave its view.

It is asked at the end of the view it has, with the same instructions and tools, so that the
question costs little where a gateway caches. Each finding is a row of its own, so there is never a
summary of a summary. The work goes on without them when they cannot be made: the trail has it all.
"""

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import SpendPurpose, StrandRole
from dobby.core.errors import DobbyError
from dobby.core.tokens import text_tokens
from dobby.gateway.types import Finish
from dobby.store.tables import (
    ClaimRow,
    CommandRow,
    MessageKind,
    NoteKind,
    NoteRow,
    SourceRow,
    ToolCallRow,
)

from .equipment import Equipped, may
from .kit import Hold
from .records import View
from .view import WIDE, Context, Stored, joined

log = logging.getLogger(__name__)

_MUCH = 32_000  # tokens that leave the view, before it is worth a question
_AT_AN_END = 2_000  # the same where a round ends or a new start is made
_WORDS = 400
_TOKENS_A_WORD = 4
_THINKING = 8_000  # tokens more for a model that may think first, which counts as output
_KINDS = {
    "found": NoteKind.FOUND, "failed": NoteKind.FAILED,
    "open": NoteKind.OPEN, "next": NoteKind.NEXT,
}  # fmt: skip
_LINE = re.compile(r"[\s*#-]*(found|failed|open|next)\W*?:\W*(\S.*)", re.IGNORECASE)
_NUMBER = r"\d{1,6}\b(?![.,]\d)"  # the "4" of "4,500 pens" is none
_REF = re.compile(
    rf"\[?(?:\b(?P<source>source {_NUMBER})"
    rf"|\bsources (?P<several>{_NUMBER}(?:(?:\s*,\s*(?:and\s+)?|\s*&\s*|\s+and\s+){_NUMBER})*)"
    r"|\^?\b(?P<number>[rci]\d{1,9})\b)\]?",
    re.IGNORECASE,
)
_NEEDS = {"source": SourceRow, "r": ToolCallRow, "c": ClaimRow, "i": CommandRow}


@dataclass(frozen=True)
class Finding:
    kind: NoteKind
    text: str
    refs: list[str]


async def note_findings(
    hold: Hold, agent: Equipped, view: View, context: Context, reason: str
) -> None:
    """Never raises because of the model, its price or its gateway."""
    if agent.working < WIDE or reason not in ("size", "let_go", "round", "stall"):
        return
    async with hold.kit.database.session() as session:
        covered = await _covered(session, agent.strand.id)
    if _leaving(view.messages, covered) <= (_MUCH if reason in ("size", "let_go") else _AT_AN_END):
        return
    prompt = hold.kit.prompts.render("findings", model=agent.strand.model, words=str(_WORDS))
    if context.tokens + text_tokens(prompt.text) > agent.window.room:
        return
    most = _WORDS * _TOKENS_A_WORD + (_THINKING if may(agent.model.reasoning) else 0)
    asked = joined([*context.messages, {"role": "user", "content": prompt.text}])
    try:
        question = await agent.question(hold, asked, SpendPurpose.SUMMARY)
        answer = await hold.kit.models.complete(
            replace(
                question,
                max_output=min(most, agent.window.output),
                prompts=(*question.prompts, prompt),
            )
        )
    except DobbyError as error:
        log.warning("No findings of %s: %s", agent.strand.id, error.message)
        return
    text = answer.text
    if answer.finish == Finish.LENGTH:  # the last line may end in half a figure
        text = text.rpartition("\n")[0]
    await _store(hold, agent, read_findings(text), view.messages[-1].position)


def _leaving(messages: Sequence[Stored], covered: int) -> int:
    brought = (MessageKind.SAID, MessageKind.RESULT)
    return sum(m.tokens for m in messages if m.position > covered and m.kind in brought)


def read_findings(answer: str) -> list[Finding]:
    """One for each line that begins as it was asked for. Everything else is left out."""
    found = []
    for line in answer.splitlines():
        if match := _LINE.match(line):
            refs = [ref for each in _REF.finditer(match[2]) for ref in _plain(each)]
            found.append(Finding(_KINDS[match[1].lower()], match[2].strip(), refs))
    return found


def _plain(ref: re.Match[str]) -> list[str]:
    """ "sources 2 and 4" are two."""
    if ref["several"]:
        return [f"source {number}" for number in re.findall(r"\d+", ref["several"])]
    return [(ref["source"] or ref["number"]).lower()]


def checked(finding: Finding, known: set[str]) -> Finding | None:
    """Without references to what does not exist. A fact that then has none was made up."""

    def kept(ref: re.Match[str]) -> str:
        there = [each for each in _plain(ref) if each in known]
        return ref[0] if len(there) == len(_plain(ref)) else " and ".join(there)

    text = _REF.sub(kept, finding.text)
    refs = [ref for ref in finding.refs if ref in known]
    if finding.kind == NoteKind.FOUND and not refs:
        return None
    return Finding(finding.kind, " ".join(text.split()), refs)


async def _store(hold: Hold, agent: Equipped, found: Sequence[Finding], through: int) -> None:
    async with hold.write() as (session, job):
        known = await _known(session, job.id, {ref for each in found for ref in each.refs})
        now = hold.kit.clock.now()
        kept = [each for one in found if (each := checked(one, known))]
        for at, each in enumerate(kept):
            session.add(
                NoteRow(
                    job_id=job.id,
                    strand_id=agent.strand.id,
                    kind=each.kind,
                    text=each.text,
                    through_position=through,
                    round=job.round if agent.strand.role == StrandRole.LEAD else agent.strand.round,
                    refs=each.refs,
                    created_at=now + timedelta(microseconds=at),  # in the order they were written
                )
            )


async def _covered(session: AsyncSession, strand_id: str) -> int:
    """The last message that findings were made of."""
    query = select(NoteRow.through_position).where(
        NoteRow.strand_id == strand_id, NoteRow.through_position.is_not(None)
    )
    return await session.scalar(query.order_by(NoteRow.through_position.desc()).limit(1)) or 0


async def _known(session: AsyncSession, job_id: str, refs: set[str]) -> set[str]:
    known = set[str]()
    for start, table in _NEEDS.items():
        numbers = {
            int(ref.removeprefix(start)): ref
            for ref in refs
            if ref.startswith(start) and ref.removeprefix(start).strip().isdigit()
        }
        if numbers:
            query = select(table.number).where(
                table.job_id == job_id, table.number.in_(numbers.keys())
            )
            known |= {numbers[number] for number in await session.scalars(query)}
    return known
