"""Counting which parts of the material a model was really sent.

A tool says which part of a source stands where in its result. What was cut off that result on its
way into the conversation was not sent, and does not count until `recall` brings it back. Nor does
anything count before the model has answered the question that it stood in.
"""

import re
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.sources.coverage import LOOKED, SHOWN
from dobby.store.tables import JobFileRow, MaterialPartRow, SourceRow, StrandRow, ToolCallRow
from dobby.tools.looking_back import Recall
from dobby.tools.references import result_number

from . import pictures
from .view import Stored

_UNTIL = re.compile(r"\n\[Characters \d+ to (\d+) of \d+\. Continue at \d+\.\]")
_CUT = re.compile(r"\n\[Shortened\. For the rest call recall with id \S+, start (\d+)\.\]$")
_NUMBER = re.compile(r"\n\[r\d+\]$")
_MARK = 40  # characters at most before what `recall` brought back


async def note_sent(
    session: AsyncSession, strand: StrandRow, new: Sequence[Stored], *, at: datetime
) -> list[str]:
    """`new` is what the agent has now answered, as it was sent. The letters of the material that
    was in it."""
    sent = {int(each.ref[1:]): each.raw["content"] for each in new if each.ref}
    rows = await session.scalars(
        select(ToolCallRow)
        .where(ToolCallRow.job_id == strand.job_id, ToolCallRow.number.in_(sent))
        .order_by(ToolCallRow.number)
    )
    calls = rows.all()
    seen = set[str]().union(*(pictures.shown_in(each.raw) for each in new))
    looked = [
        call.id
        for call in calls
        # The agent reads what a model saw for it, or it sees the pictures itself.
        if call.data.get("seen_by")
        or any(picture.sha256 in seen for picture in pictures.of_call(call.data))
    ]
    answers = [(call, sent[call.number]) for call in calls]
    letters = await note_shown(session, strand, answers, at=at)
    if looked:
        letters += await note_looked(session, strand, looked, at=at)
    return sorted(set(letters))


async def note_shown(
    session: AsyncSession,
    strand: StrandRow,
    answers: Sequence[tuple[ToolCallRow, str]],
    *,
    at: datetime,
) -> list[str]:
    """`answers` are the calls of one turn, each with the text that goes into the conversation.
    Returns the letters of the material that was in it."""
    ranges: list[tuple[str, int, int]] = []
    for call, sent in answers:
        if call.tool == Recall.name and "shown" not in call.data:
            ranges += await _recalled(session, call, sent)
        else:
            ranges += _within(call.data, 0, _length(call, sent))
    if not ranges:
        return []
    named = select(SourceRow).where(SourceRow.id.in_([source_id for source_id, _, _ in ranges]))
    sources = {source.id: source for source in await session.scalars(named)}
    letters = await session.scalars(
        select(JobFileRow.letter).where(
            JobFileRow.job_id == strand.job_id,
            JobFileRow.file_id.in_([source.file_id for source in sources.values()]),
        )
    )
    for source_id, start, end in ranges:
        source = sources.get(source_id)
        if source is not None and source.file_id:
            session.add(
                MaterialPartRow(
                    job_id=strand.job_id,
                    file_id=source.file_id,
                    member=source.member,
                    start=start,
                    end=end,
                    how=SHOWN,
                    strand_id=strand.id,
                    at=at,
                )
            )
    return sorted(letters)


async def note_looked(
    session: AsyncSession, strand: StrandRow, calls: Sequence[str], *, at: datetime
) -> list[str]:
    """`calls` are those whose pictures a model that sees was sent, be it the agent's own or the one
    that looks for it. The letters of the material that
    it had not looked at before."""
    looked = select(ToolCallRow.data["looked"]).where(
        ToolCallRow.id.in_(calls), ToolCallRow.data.has_key("looked")
    )
    before = {
        (row.file_id, row.member, row.start)
        for row in await session.scalars(
            select(MaterialPartRow).where(
                MaterialPartRow.job_id == strand.job_id, MaterialPartRow.how == LOOKED
            )
        )
    }
    found = set()
    for each in (await session.scalars(looked)).all():
        file_id, member, page = each["file_id"], each["member"], each["page"]
        if (file_id, member, page) not in before:
            before.add((file_id, member, page))
            found.add(file_id)
            session.add(
                MaterialPartRow(
                    job_id=strand.job_id,
                    file_id=file_id,
                    member=member,
                    start=page,
                    end=page,
                    how=LOOKED,
                    strand_id=strand.id,
                    at=at,
                )
            )
    letters = select(JobFileRow.letter).where(
        JobFileRow.job_id == strand.job_id, JobFileRow.file_id.in_(found)
    )
    return sorted(await session.scalars(letters)) if found else []


async def _recalled(
    session: AsyncSession, call: ToolCallRow, sent: str
) -> list[tuple[str, int, int]]:
    """The part of an earlier result that this one brought back."""
    earlier = await _reopened(session, call)
    start = call.data.get("start")
    if earlier is None or start is None:  # it brought nothing
        return []
    noted = _UNTIL.findall(call.result)
    end = int(noted[-1]) if noted else len(earlier.result)
    if _length(call, sent) != len(call.result):
        end = min(end, start + _length(call, sent) - _MARK)
    while earlier.tool == Recall.name:  # what one brought back was cut off, and is read on here
        start, end = _before_it(earlier, start), _before_it(earlier, end)
        earlier = await _reopened(session, earlier)
        if earlier is None:
            return []
    return _within(earlier.data, start, end)


async def _reopened(session: AsyncSession, recall: ToolCallRow) -> ToolCallRow | None:
    number = result_number(str(recall.arguments.get("id", "")))
    if number is None:
        return None
    return await session.scalar(
        select(ToolCallRow).where(ToolCallRow.job_id == recall.job_id, ToolCallRow.number == number)
    )


def _before_it(recall: ToolCallRow, place: int) -> int:
    """A place in what `recall` brought back, as a place in the result that it was taken from."""
    mark = recall.result.find("\n") + 1 if recall.result.startswith("<outside from=") else 0
    noted = _UNTIL.findall(recall.result)
    place = int(recall.data["start"]) + max(0, place - mark)
    return min(place, int(noted[-1])) if noted else place


def _length(call: ToolCallRow, sent: str) -> int:
    """How much of the result, from its start, is in the text that was sent."""
    if _NUMBER.sub("", sent) == call.result or sent == call.result:
        return len(call.result)
    cut = _CUT.search(sent)
    return int(cut[1]) if cut else 0


def _within(data: dict[str, Any], first: int, last: int) -> list[tuple[str, int, int]]:
    """The ranges of sources that stand between two characters of a result."""
    found = []
    for piece in data.get("shown") or []:
        (start, end), (at, until) = piece["range"], piece["place"]
        low, high = max(first, at), min(last, until)
        if low >= high or until <= at:
            continue
        # With numbers before its lines a piece is longer than its source, so a cut is in
        # proportion, and a little less rather than more.
        share = (end - start) / (until - at)
        begins = start if low == at else start + int((low - at) * share) + 1
        ends = end if high == until else start + int((high - at) * share)
        if ends > begins:
            found.append((piece["source_id"], begins, ends))
    return found
