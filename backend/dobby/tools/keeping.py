"""Questions, milestones, decisions and notes: records only the agent itself writes."""

from typing import Literal

from pydantic import Field
from sqlalchemy import and_, select

from dobby.contract import Verb
from dobby.core.clock import Clock
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import (
    ActionRow,
    DecisionRow,
    JobRow,
    MemoryUseRow,
    MemoryVersionRow,
    MilestoneRow,
    NoteKind,
    NoteRow,
    QuestionRow,
    SourceRow,
    ToolCallRow,
)

from .base import ToolContext, ToolFailed, ToolResult, in_one_line
from .builtin import EVERY_AGENT, Arguments, BuiltIn

_MOST_OPEN_QUESTIONS = 5
_RECALL_LENGTH = 12_000
_LONGEST_LINE = 500  # characters of one decision or its reason


class _Keeper(BuiltIn):
    """Each call creates one row named after it, so a call that is repeated creates nothing."""

    verb = Verb.DRAFT

    def __init__(self, database: Database, events: EventLog, clock: Clock) -> None:
        self._database = database
        self._events = events
        self._clock = clock


class AskPersonArguments(Arguments):
    question: str = Field(min_length=5, max_length=1_000, description="One question.")
    why: str = Field(min_length=3, max_length=1_000, description="What depends on the answer.")
    options: list[str] = Field(default=[], max_length=6, description="Likely answers.")
    assumption: str = Field(max_length=1_000, description="What you assume until they answer.")
    blocking: bool = Field(
        default=False, description="True if the work cannot be finished without the answer."
    )


class AskPerson(_Keeper):
    name = "ask_person"
    schema = AskPersonArguments

    async def __call__(self, ctx: ToolContext, args: AskPersonArguments) -> ToolResult:
        key = ctx.record_id("qst")
        async with self._database.session() as session:
            open_questions = (
                await session.scalars(
                    select(QuestionRow).where(
                        QuestionRow.job_id == ctx.job_id,
                        QuestionRow.answer.is_(None),
                        QuestionRow.id != key,
                    )
                )
            ).all()
            if any(_same(row.text, args.question) for row in open_questions):
                raise ToolFailed("You have asked this already. Go on with what does not need it.")
            if len(open_questions) >= _MOST_OPEN_QUESTIONS:
                raise ToolFailed(
                    f"{len(open_questions)} questions are still open. Decide this one yourself and "
                    "record the assumption with record_progress."
                )
            if await session.get(QuestionRow, key) is None:
                session.add(
                    QuestionRow(
                        id=key,
                        job_id=ctx.job_id,
                        text=args.question,
                        why=args.why,
                        options=args.options,
                        blocking=args.blocking,
                        assumption=args.assumption,
                        asked_at=self._clock.now(),
                    )
                )
                data = {"question_id": key, "blocking": args.blocking}
                await self._events.append(session, ctx.job_id, "question.asked", data, "agent")
        text = "Asked. Go on with everything that does not depend on the answer"
        text += "; call submit when nothing else is left." if args.blocking else "."
        return ToolResult(text, {"question_id": key})


def _same(one: str, other: str) -> bool:
    return " ".join(one.casefold().split()) == " ".join(other.casefold().split())


class RecordProgressArguments(Arguments):
    kind: Literal["milestone", "decision"] = Field(
        description="milestone: a part of the result exists. decision: a choice you made."
    )
    text: str = Field(min_length=5, max_length=500, description="One sentence for the person.")
    reason: str = Field(default="", max_length=1_000, description="For a decision: why.")


class RecordProgress(_Keeper):
    name = "record_progress"
    schema = RecordProgressArguments

    async def __call__(self, ctx: ToolContext, args: RecordProgressArguments) -> ToolResult:
        is_milestone = args.kind == "milestone"
        key = ctx.record_id("mil" if is_milestone else "dec")
        now = self._clock.now()
        async with self._database.session() as session:
            if await session.get(MilestoneRow if is_milestone else DecisionRow, key) is None:
                session.add(
                    MilestoneRow(id=key, job_id=ctx.job_id, text=args.text, at=now)
                    if is_milestone
                    else DecisionRow(
                        id=key,
                        job_id=ctx.job_id,
                        text=args.text,
                        rationale=args.reason,
                        by="agent",
                        at=now,
                    )
                )
                await self._events.append(
                    session, ctx.job_id, args.kind, {"id": key, "text": args.text}, "agent"
                )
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
        data = {"id": args.id}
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
            call = await session.get(ToolCallRow, key)
        if call is None or call.job_id != ctx.job_id:
            raise ToolFailed(
                f"There is no earlier result {key}. Use the id from the pointer. For the text of a "
                "source use read_source."
            )
        return call.result
