"""Bringing what people say to the agents it concerns, while they work.

No model decides who gets what. The rows alone do.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import CommandKind, CommandStatus, CommandTiming, StrandRole
from dobby.store.events import EventLog
from dobby.store.tables import (
    ClauseRow,
    CommandRow,
    EventRow,
    JobFileRow,
    JobRow,
    QuestionRow,
    StrandRow,
    StrandStatus,
)

from .words import send_word

AT_WORK = (StrandStatus.RUNNING, StrandStatus.WAITING)
_SPOKEN = (CommandKind.STEER, CommandKind.REVISE)
_NOT_IN_FORCE = (CommandStatus.SUPERSEDED, CommandStatus.WITHDRAWN)
_BY_PEOPLE = (
    "command.received",
    "command.withdrawn",
    "brief.changed",
    "limits.changed",
    "question.answered",
    "material.added",
    "material.changed",
)
_CHANGES_WORK = (
    "command.applied",
    "command.withdrawn",
    "brief.changed",
    "question.answered",
    "material.added",
    "material.changed",
    "strand.returned",
)
_NOT_PEOPLE = ("engine", "agent")


@dataclass(frozen=True)
class Routed:
    cut: frozenset[str] = frozenset()  # assistants whose model call must not go on
    wakes_lead: bool = False  # it waits for its assistants, and has to hear this first


async def assistants_at_work(session: AsyncSession, job_id: str) -> list[StrandRow]:
    """In the order in which they were given their work."""
    rows = await session.scalars(
        select(StrandRow)
        .where(
            StrandRow.job_id == job_id,
            StrandRow.role == StrandRole.ASSISTANT,
            StrandRow.status.in_(AT_WORK),
        )
        .order_by(StrandRow.created_at, StrandRow.id)
    )
    return list(rows)


async def is_waiting(session: AsyncSession, job_id: str) -> bool:
    """Whether `route` has anything to do."""
    routed = select(JobRow.routed_seq).where(JobRow.id == job_id).scalar_subquery()
    return bool(await session.scalar(select(_said_after(job_id, routed).exists())))


async def route(session: AsyncSession, events: EventLog, job: JobRow) -> Routed:
    """Pass on everything people did since the last time. The caller holds the job's row, as does
    everybody who writes such an event, so nothing can still arrive before what is seen here."""
    said = list(await session.scalars(_said_after(job.id, job.routed_seq).order_by(EventRow.seq)))
    if not said:
        return Routed()
    job.routed_seq = said[-1].seq
    passing = _Passing(session, events, job, await assistants_at_work(session, job.id))
    for event in said:
        await passing.on(event)
    return Routed(frozenset(passing.cut), passing.wakes_lead)


def _said_after(job_id: str, seq: Any) -> Any:
    return select(EventRow).where(
        EventRow.job_id == job_id,
        EventRow.seq > seq,
        EventRow.type.in_(_BY_PEOPLE),
        EventRow.actor.not_in(_NOT_PEOPLE),
    )


class _Passing:
    def __init__(
        self, session: AsyncSession, events: EventLog, job: JobRow, at_work: Sequence[StrandRow]
    ) -> None:
        self._session = session
        self._events = events
        self._job = job
        self._at_work = at_work
        self.cut: set[str] = set()
        self.wakes_lead = False

    async def on(self, event: EventRow) -> None:
        data = event.data
        match event.type:
            case "command.received":
                await self._command(await self._session.get(CommandRow, data["command_id"]))
            case "command.withdrawn":
                self.wakes_lead = True
                await self._withdrawal(event)
            case "brief.changed" if data.get("changes") != ["confirmed"]:
                self.wakes_lead = True
                await self._line(event)
            case "limits.changed":
                # What they are now is added when it is read.
                await self._tell(self._at_work, limits_by=event.actor)
            case "question.answered":
                question = await self._session.get(QuestionRow, data["question_id"])
                self.wakes_lead |= question is not None and not question.agreed
            case "material.added":
                self.wakes_lead = True
                await self._replacement(event)
            case "material.changed":
                self.wakes_lead = True
                letter = data["letter"]
                text = f"{event.actor} changed or took back material {letter}. Look at it again."
                await self._tell(self._with_material([letter]), text=text)

    async def _command(self, command: CommandRow | None) -> None:
        if command is None or command.status in _NOT_IN_FORCE:
            return
        if command.kind == CommandKind.FINISH:
            self.wakes_lead = True
        if command.kind not in _SPOKEN:
            return
        for_all = command.strand_id is None
        to = concerned(command, self._at_work, await _line_number(self._session, command))
        if not for_all and not to:
            await self._give_back(command)
        self.wakes_lead |= for_all or not to
        await self._tell(to, command_id=command.id)
        if command.timing == CommandTiming.NOW:
            self.cut |= {each.id for each in to}
        data = {"command_id": command.id, "strand_ids": [each.id for each in to]}
        await self._events.append(self._session, self._job.id, "command.routed", data)

    async def _give_back(self, command: CommandRow) -> None:
        """The one it was meant for is not at work any more, so the lead has to hear it."""
        data = {"strand_id": command.strand_id, "command_id": command.id}
        await self._events.append(self._session, self._job.id, "strand.returned", data, command.by)

    async def _withdrawal(self, event: EventRow) -> None:
        """Only those who were told of it have to know."""
        command = await self._session.get(CommandRow, event.data["command_id"])
        if command is None:
            return
        told = await self._session.scalars(
            select(EventRow.data["strand_id"].astext).where(
                EventRow.job_id == self._job.id,
                EventRow.type == "strand.told",
                EventRow.data["command_id"].astext == command.id,
            )
        )
        knows = set(told)
        now = "holds again" if event.data.get("withdrawn") is False else "does not count any more"
        text = f"{event.actor} says that this {now}: “{command.text}”"
        await self._tell([each for each in self._at_work if each.id in knows], text=text)

    async def _line(self, event: EventRow) -> None:
        clause = await self._session.get(ClauseRow, event.data.get("clause_id") or "")
        if clause is None:
            return
        now = f"is now: {clause.text}" if clause.active else "no longer applies."
        text = f"{event.actor} changed the brief. Line {clause.number} {now}"
        await self._tell(_with_line(self._at_work, clause.number), text=text)

    async def _replacement(self, event: EventRow) -> None:
        old = await self._session.scalars(
            select(JobFileRow).where(
                JobFileRow.job_id == self._job.id,
                JobFileRow.replaced_by.in_(event.data["letters"]),
            )
        )
        for row in old:
            text = f"{event.actor} replaced material {row.letter} by {row.replaced_by}. Use that."
            await self._tell(self._with_material([row.letter]), text=text)

    def _with_material(self, letters: Iterable[str]) -> list[StrandRow]:
        wanted = set(letters)
        return [
            each for each in self._at_work if not each.materials or wanted & set(each.materials)
        ]

    async def _tell(self, to: Iterable[StrandRow], **word: str) -> None:
        for strand in to:
            await send_word(self._session, self._events, strand, sender="person", **word)


def concerned(
    command: CommandRow, at_work: Sequence[StrandRow], line: int | None
) -> list[StrandRow]:
    """The assistants that have to know what somebody said."""
    if command.strand_id is not None:
        return [each for each in at_work if each.id == command.strand_id]
    if command.deliverable_id or command.passage or command.places:
        return []  # about the words of a file, which only the lead writes
    return list(at_work) if line is None else _with_line(at_work, line)


def _with_line(at_work: Sequence[StrandRow], line: int) -> list[StrandRow]:
    return [each for each in at_work if not each.lines or line in each.lines]


async def _line_number(session: AsyncSession, command: CommandRow) -> int | None:
    clause = await session.get(ClauseRow, command.clause_id) if command.clause_id else None
    return clause.number if clause else None


async def tell_newcomer(
    session: AsyncSession, events: EventLog, job: JobRow, strand: StrandRow
) -> None:
    """What was passed on before this one existed and is not yet part of what every agent reads."""
    routed = exists().where(
        EventRow.job_id == job.id,
        EventRow.type == "command.routed",
        EventRow.data["command_id"].astext == CommandRow.id,
    )
    waiting = await session.scalars(
        select(CommandRow)
        .where(
            CommandRow.job_id == job.id,
            CommandRow.status == CommandStatus.RECEIVED,
            CommandRow.kind.in_(_SPOKEN),
            routed,
        )
        .order_by(CommandRow.number)
    )
    for command in waiting.all():
        if concerned(command, [strand], await _line_number(session, command)):
            await send_word(session, events, strand, sender="person", command_id=command.id)


# --- what the lead does with them -------------------------------------------------------------


def came_back(job_id: str) -> Any:
    """Whether a command was meant for an assistant that ended before it read it. From then on it
    is for the lead."""
    return exists().where(
        EventRow.job_id == job_id,
        EventRow.type == "strand.returned",
        EventRow.data["command_id"].astext == CommandRow.id,
    )


async def note_seen(session: AsyncSession, job: JobRow, lead_id: str) -> None:
    """The lead has answered a question that had every instruction and answer in it so far."""
    lead = await session.get_one(StrandRow, lead_id)
    returned = came_back(job.id).where(EventRow.seq <= lead.told_seq)
    commands = await session.scalars(
        select(CommandRow).where(
            CommandRow.job_id == job.id,
            CommandRow.status == CommandStatus.APPLIED,
            CommandRow.seen_at_step.is_(None),
            CommandRow.strand_id.is_(None) | (CommandRow.strand_id == lead.id) | returned,
        )
    )
    told = exists().where(  # somebody may have answered while the lead was writing
        EventRow.job_id == job.id,
        EventRow.type == "question.answered",
        EventRow.seq <= lead.told_seq,
        EventRow.data["question_id"].astext == QuestionRow.id,
    )
    questions = await session.scalars(
        select(QuestionRow).where(
            QuestionRow.job_id == job.id,
            QuestionRow.answer.is_not(None),
            QuestionRow.seen_at_step.is_(None),
            told,
        )
    )
    for row in [*commands, *questions]:
        row.seen_at_step = job.step


async def has_news(session: AsyncSession, lead_id: str) -> bool:
    """Whether people did something it was not told yet that may change the work. A yes to what it
    assumed changes nothing."""
    lead = await session.get_one(StrandRow, lead_id)
    said = await session.scalars(
        select(EventRow).where(
            EventRow.job_id == lead.job_id,
            EventRow.seq > lead.told_seq,
            EventRow.type.in_(_CHANGES_WORK),
            EventRow.actor.not_in(_NOT_PEOPLE),
        )
    )
    for event in said.all():
        match event.type:
            case "command.applied":
                command = await session.get(CommandRow, event.data["command_id"])
                if command and command.kind in _SPOKEN and command.strand_id in (None, lead_id):
                    return True
            case "question.answered":
                question = await session.get(QuestionRow, event.data["question_id"])
                if question and not question.agreed:
                    return True
            case "brief.changed" if event.data.get("changes") == ["confirmed"]:
                pass
            case _:
                return True
    return False
