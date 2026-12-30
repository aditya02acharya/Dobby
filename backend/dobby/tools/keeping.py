"""Open points, milestones and notes: records only the agent itself writes."""

from collections.abc import Sequence
from typing import Literal

from pydantic import Field
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import Effect, JobMode, Verb
from dobby.core.clock import Clock
from dobby.jobs.asking import LATER, Point, asked, guess_in
from dobby.sources.coverage import readings
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import (
    ActionRow,
    ClauseRow,
    DecisionRow,
    JobRow,
    MemoryUseRow,
    MemoryVersionRow,
    MilestoneRow,
    NoteKind,
    NoteRow,
    QuestionRow,
    SourceRow,
    StrandRow,
    ToolCallRow,
)

from .base import ToolContext, ToolFailed, ToolResult, in_one_line
from .builtin import EVERY_AGENT, Arguments, BuiltIn
from .files import file_line
from .finishing import report_of
from .workspace import given_items

_RECALL_LENGTH = 12_000
_LONGEST_LINE = 500  # characters of one decision or its reason


class _Keeper(BuiltIn):
    """Each call creates one row named after it, so a call that is repeated creates nothing."""

    verb = Verb.DRAFT

    def __init__(self, database: Database, events: EventLog, clock: Clock) -> None:
        self._database = database
        self._events = events
        self._clock = clock


class OpenPointArguments(Arguments):
    question: str = Field(
        min_length=5, max_length=1_000, description="One question, answered in a few words."
    )
    assumption: str = Field(
        default="",
        max_length=1_000,
        description="What you go on with until then. Empty if no guess is sensible, or if they "
        "asked to see something first.",
    )
    why: str = Field(
        min_length=3,
        max_length=300,
        description="What the guess rests on, and from which value on a wrong one would change "
        "something.",
    )
    changes: Literal["recipient", "cost", "result", "little"] = Field(
        description="What a wrong guess would change. cost: here or outside."
    )
    options: list[str] = Field(default=[], max_length=4, description="Other likely answers.")
    line: int = Field(default=0, ge=0, description="Line of the brief it is about.")


class OpenPoint(_Keeper):
    name = "open_point"
    schema = OpenPointArguments

    async def __call__(self, ctx: ToolContext, args: OpenPointArguments) -> ToolResult:
        key = ctx.record_id("qst")
        assumption = guess_in(args.assumption)
        async with self._database.session() as session:
            # Calls of one step run side by side. With the job locked, each gets its own number.
            job = await session.get_one(JobRow, ctx.job_id, with_for_update={"key_share": True})
            if (known := await session.get(QuestionRow, key)) is not None:
                return _recorded(known)  # the call is made again after a crash
            points = (
                await session.scalars(
                    select(QuestionRow)
                    .where(QuestionRow.job_id == ctx.job_id, QuestionRow.replaced_by.is_(None))
                    .order_by(QuestionRow.number)
                )
            ).all()
            clause_id = await _line(session, ctx.job_id, args.line)
            earlier = [each for each in points if _is_about(each, args.question, clause_id)]
            for each in earlier:
                if each.answer is not None:
                    raise ToolFailed(
                        f"{each.answered_by} has answered this: {each.answer} Go by that."
                    )
                if each.is_awaited and assumption:
                    # Otherwise "show me the outline first" could be guessed away.
                    raise ToolFailed(
                        f"p{each.number} waits for a person, and a guess cannot take the place of "
                        "their answer. Go on with what does not rest on it."
                    )
                if _says_the_same(each, args, assumption):
                    raise ToolFailed(
                        f"This is recorded already, as p{each.number}. Go on with what does not "
                        "need it."
                    )
            waiting = [
                each
                for each in points
                if each.is_open and each.asked and each.assumption and each not in earlier
            ]
            [put_to_person] = asked(
                [Point(assumption, Effect(args.changes))],
                already=len(waiting),
                most=LATER,
                short_answer=job.mode == JobMode.DIRECT,
            )
            highest = await session.scalar(
                select(func.max(QuestionRow.number)).where(QuestionRow.job_id == ctx.job_id)
            )
            point = QuestionRow(
                id=key,
                job_id=ctx.job_id,
                number=(highest or 0) + 1,
                text=args.question,
                why=args.why,
                options=args.options,
                assumption=assumption,
                changes=Effect(args.changes),
                clause_id=clause_id,
                asked=put_to_person,
                asked_at=self._clock.now(),
            )
            session.add(point)
            for each in earlier:
                each.replaced_by = key
            data = {"question_id": key, "asked": put_to_person, "text": args.question}
            await self._events.append(session, ctx.job_id, "question.asked", data, "agent")
            return _recorded(point, earlier)


def _recorded(point: QuestionRow, earlier: Sequence[QuestionRow] = ()) -> ToolResult:
    if point.is_awaited:
        text = (
            "Asked. Go on with everything that does not rest on it; call submit when nothing else "
            "is left."
        )
    else:
        done = "and asked" if point.asked else "for the result; the person is not asked now"
        text = (
            f"Recorded {done}. Do first what does not rest on it, then go on with your assumption "
            "and say it in the work."
        )
    for each in earlier:
        if not _same(each.text, point.text):  # about the same line, and perhaps another matter
            text += (
                f" This replaces p{each.number}, “{in_one_line(each.text)}” If that is still open "
                "too, record it again without a line."
            )
    return ToolResult(f"p{point.number}: {text}", {"question_id": point.id})


async def _line(session: AsyncSession, job_id: str, number: int) -> str | None:
    if not number:
        return None
    clause = await session.scalar(
        select(ClauseRow).where(ClauseRow.job_id == job_id, ClauseRow.number == number)
    )
    if clause is None or not clause.active:  # nobody would hear of a guess about a line that went
        raise ToolFailed(f"The brief has no line {number}. Leave it out, or use a line it has.")
    return clause.id


def _is_about(point: QuestionRow, question: str, clause_id: str | None) -> bool:
    """The same question, or one about the same line that nobody has answered. After an answer
    there may be another question about that line."""
    if _same(point.text, question):
        return True
    return clause_id is not None and point.clause_id == clause_id and point.is_open


def _says_the_same(point: QuestionRow, args: OpenPointArguments, assumption: str) -> bool:
    return (
        _same(point.text, args.question)
        and _same(point.assumption, assumption)
        and _same(point.why, args.why)
        and point.changes == args.changes
    )


def _same(one: str, other: str) -> bool:
    return " ".join(one.casefold().split()) == " ".join(other.casefold().split())


class RecordProgressArguments(Arguments):
    text: str = Field(min_length=5, max_length=500, description="One sentence for the person.")


class RecordProgress(_Keeper):
    name = "record_progress"
    schema = RecordProgressArguments

    async def __call__(self, ctx: ToolContext, args: RecordProgressArguments) -> ToolResult:
        key = ctx.record_id("mil")
        async with self._database.session() as session:
            if await session.get(MilestoneRow, key) is None:
                now = self._clock.now()
                session.add(MilestoneRow(id=key, job_id=ctx.job_id, text=args.text, at=now))
                data = {"id": key, "text": args.text}
                await self._events.append(session, ctx.job_id, "milestone", data, "agent")
        return ToolResult("Recorded.", {"id": key})


class TakeNoteArguments(Arguments):
    text: str = Field(min_length=1, max_length=4_000)


class TakeNote(_Keeper):
    name = "take_note"
    schema = TakeNoteArguments
    roles = EVERY_AGENT

    async def __call__(self, ctx: ToolContext, args: TakeNoteArguments) -> ToolResult:
        key = ctx.record_id("not")
        async with self._database.session() as session:
            if await session.get(NoteRow, key) is None:
                session.add(
                    NoteRow(
                        id=key,
                        job_id=ctx.job_id,
                        strand_id=ctx.strand_id,
                        kind=NoteKind.RUNNING,
                        text=args.text,
                        created_at=self._clock.now(),
                    )
                )
        return ToolResult("Noted.")


def decision_line(row: DecisionRow) -> str:
    """A decision as the state of a job shows it, and as `recall` gives the older ones."""
    because = f" Because: {in_one_line(row.rationale, _LONGEST_LINE)}" if row.rationale else ""
    return f"{in_one_line(row.text, _LONGEST_LINE)}{because} ({row.by})"


def action_line(row: ActionRow) -> str:
    return f"{in_one_line(row.title)} to {in_one_line(row.destination)}: {row.status}"


class RecallArguments(Arguments):
    id: str = Field(description="The id in the pointer, such as tcl_….")
    start: int = Field(default=0, ge=0, description="Character to start from.")


class Recall(BuiltIn):
    """Reopens what was shortened: an earlier result, or a part of the state such as the notes."""

    name = "recall"
    schema = RecallArguments
    roles = EVERY_AGENT

    def __init__(self, database: Database) -> None:
        self._database = database

    async def __call__(self, ctx: ToolContext, args: RecallArguments) -> ToolResult:
        text = await self._stored(ctx, args.id.strip())
        part = text[args.start : args.start + _RECALL_LENGTH]
        end = args.start + len(part)
        if end < len(text):
            part += f"\n[Characters {args.start} to {end} of {len(text)}. Continue at {end}.]"
        # What was marked as somebody else's words must be marked in every part of it.
        origin = "an earlier result" if "<outside from=" in text else ""
        data = {"id": args.id, "start": args.start}
        return ToolResult(part or "There is nothing after that point.", data, origin=origin)

    async def _stored(self, ctx: ToolContext, key: str) -> str:
        async with self._database.session() as session:
            if key == "request":
                job = await session.get(JobRow, ctx.job_id)
                return job.request if job else ""
            if key == "notes":
                notes = await session.scalars(
                    select(NoteRow.text)
                    .where(NoteRow.strand_id == ctx.strand_id)
                    .order_by(NoteRow.created_at)
                )
                return "\n".join(notes)
            if key == "advice":
                advice = await session.scalars(
                    select(MemoryVersionRow.text)
                    .join(
                        MemoryUseRow,
                        and_(
                            MemoryUseRow.memory_id == MemoryVersionRow.memory_id,
                            MemoryUseRow.version == MemoryVersionRow.version,
                        ),
                    )
                    .where(MemoryUseRow.job_id == ctx.job_id)
                    .order_by(MemoryUseRow.memory_id)
                )
                return "\n".join(advice)
            if key == "sources":
                sources = await session.scalars(
                    select(SourceRow)
                    .where(SourceRow.job_id == ctx.job_id)
                    .order_by(SourceRow.number)
                )
                return "\n".join(
                    f"[source {row.number}] “{in_one_line(row.title)}”" for row in sources
                )
            if key == "files":
                items = await given_items(session, ctx)
                read = await readings(session, ctx.job_id, items)
                return "\n".join(file_line(item, read[item.letter].coverage) for item in items)
            if key == "decisions":
                decisions = await session.scalars(
                    select(DecisionRow)
                    .where(DecisionRow.job_id == ctx.job_id)
                    .order_by(DecisionRow.at)
                )
                return "\n".join(f"- {decision_line(row)}" for row in decisions)
            if key == "actions":
                actions = await session.scalars(
                    select(ActionRow)
                    .where(ActionRow.job_id == ctx.job_id)
                    .order_by(ActionRow.proposed_at)
                )
                return "\n".join(f"- {action_line(row)}" for row in actions)
            assistant = await session.get(StrandRow, key)
            if assistant is not None and assistant.job_id == ctx.job_id and assistant.result:
                return report_of(assistant)
            call = await session.get(ToolCallRow, key)
        if call is None or call.job_id != ctx.job_id:
            raise ToolFailed(
                f"There is no earlier result {key}. Use the id from the pointer. For the text of a "
                "source use read_source."
            )
        return call.result
