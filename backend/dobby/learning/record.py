"""The parts of a finished job that could teach something, and no others.

Only four things count: checks that failed, what people said to change, what they edited, and
their verdict. Without any of these there is nothing to learn from, and no model is asked.
"""

import asyncio
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import CheckStatus, CommandKind
from dobby.core.characters import cut
from dobby.deliverables.passages import compare
from dobby.sources.said import Typed, typed
from dobby.store.blobs import Blobs
from dobby.store.session import Database
from dobby.store.tables import (
    AskAnswerRow,
    CommandRow,
    DeliverableRow,
    DeliverableVersionRow,
    EventRow,
    JobRow,
)

from .judged import result_of
from .own_words import own_words

_LONGEST = 12_000  # characters of record shown to the model
_LONGEST_PART = 600
_LONGEST_TEXT = 100_000  # characters; a repetitive longer one takes minutes to compare
_MOST_CHANGES = 6
_MOST_PROBLEMS = 3  # of one check
_AGENT = "agent"


@dataclass(frozen=True)
class Happening:
    """One line of the record."""

    text: str
    is_theirs: bool = False  # by whoever asked for the job
    said: str = ""  # what they typed, without what they quoted


@dataclass(frozen=True)
class JobRecord:
    outcome: str
    happenings: list[Happening] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(each.text for each in self.happenings)[:_LONGEST]


@dataclass(frozen=True)
class _Edit:
    """Two versions of a text next to each other, the second written by a person."""

    by: str
    filename: str
    before: str  # blob of the version it was based on
    after: str


async def read_record(database: Database, blobs: Blobs, job: JobRow) -> JobRecord:
    async with database.session() as session:
        outcome, verdict = await result_of(session, job.id)
        ended = f"{outcome.status}: {outcome.headline}" if outcome else str(job.status)
        found = list[Happening]()
        # What people said comes first, because a long record is cut off at the end.
        if verdict is not None and (verdict.note or not verdict.correct):
            judged = "right" if verdict.correct else "wrong"
            found.append(_said(job, verdict.by, f"judged the result {judged}", verdict.note))
        found += [
            _said(job, each.by, "said", each.text) for each in await _instructions(session, job.id)
        ]
        found += [Happening(each) for each in await _checks(session, job.id)]
        edits = await _edits(session, job.id)
    for edit in edits:
        changes = await _changes_of(blobs, edit)
        found += [
            Happening(f"{edit.by} edited {edit.filename}: {change}", edit.by == job.requested_by)
            for change in changes
        ]
    return JobRecord(ended, found)


def _said(job: JobRow, by: str, did: str, words: str) -> Happening:
    own = _short(own_words(words))
    is_theirs = by == job.requested_by
    return Happening(f"{by} {did}: {own}", is_theirs, own if is_theirs else "")


async def _changes_of(blobs: Blobs, edit: _Edit) -> list[str]:
    try:
        before = (await blobs.get(edit.before)).decode()
        after = (await blobs.get(edit.after)).decode()
    except UnicodeDecodeError:
        return []  # not a text: nothing can be said about what changed
    if max(len(before), len(after)) > _LONGEST_TEXT:
        return []
    # In a thread, because even that can take seconds, and the worker has jobs to do meanwhile.
    return await asyncio.to_thread(_changes, before, after)


async def _checks(session: AsyncSession, job_id: str) -> list[str]:
    """What went wrong at each check, also when it passed in the end.

    Taken from the events, because the row of a check has only its last result. That a check was
    made several times says nothing: every round of repairs makes them all again.
    """
    query = (
        select(EventRow.data)
        .where(EventRow.job_id == job_id, EventRow.type == "check.finished")
        .order_by(EventRow.seq)
    )
    names: dict[str, str] = {}
    problems: dict[str, dict[str, None]] = {}
    still_failing: set[str] = set()
    for data in await session.scalars(query):
        check_id = data["check_id"]
        if data["status"] == CheckStatus.PASSED:
            still_failing.discard(check_id)
        if data["status"] != CheckStatus.FAILED:
            continue
        names[check_id] = data["name"]
        problems.setdefault(check_id, {})[_short(data["summary"])] = None
        still_failing.add(check_id)
    return [
        f"Check failed{'' if check_id in still_failing else ' at first'}: {names[check_id]}. "
        + " Then: ".join(list(found)[:_MOST_PROBLEMS])
        for check_id, found in problems.items()
    ]


async def _instructions(session: AsyncSession, job_id: str) -> list[Typed]:
    corrections = (CommandKind.STEER, CommandKind.REVISE)
    commands = await session.scalars(
        select(CommandRow).where(CommandRow.job_id == job_id, CommandRow.kind.in_(corrections))
    )
    decisions = await session.scalars(select(AskAnswerRow).where(AskAnswerRow.job_id == job_id))
    return typed(commands, decisions)


async def _edits(session: AsyncSession, job_id: str) -> list[_Edit]:
    query = (
        select(DeliverableRow.filename, DeliverableVersionRow)
        .join(DeliverableVersionRow, DeliverableVersionRow.deliverable_id == DeliverableRow.id)
        .where(DeliverableRow.job_id == job_id, DeliverableRow.media_type.startswith("text/"))
        .order_by(DeliverableRow.id, DeliverableVersionRow.number)
    )
    edits = []
    earlier: dict[tuple[str, int], DeliverableVersionRow] = {}
    for filename, version in (await session.execute(query)).all():
        earlier[version.deliverable_id, version.number] = version
        base = earlier.get((version.deliverable_id, version.base_version or version.number - 1))
        if version.author != _AGENT and base is not None and base.number != version.number:
            edits.append(_Edit(version.author, filename, base.sha256, version.sha256))
    return edits


def _changes(before: str, after: str) -> list[str]:
    """The largest changes, as words that were replaced."""
    changed = [part for part in compare(before, after) if part.kind != "same"]
    changed.sort(key=lambda part: -max(len(part.before), len(part.after)))
    return [
        f'"{_short(part.before)}" became "{_short(part.after)}"' for part in changed[:_MOST_CHANGES]
    ]


def _short(text: str) -> str:
    return cut(" ".join(text.split()), _LONGEST_PART)
