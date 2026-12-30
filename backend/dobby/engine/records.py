"""Loading what the context of one agent is computed from."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import CommandStatus, Deliverable, EffectiveLimits, StrandRole
from dobby.store.tables import (
    ActionRow,
    BriefRow,
    ClauseRow,
    CommandRow,
    DecisionRow,
    JobRow,
    MessageRow,
    NoteKind,
    NoteRow,
    QuestionRow,
    SourceRow,
    StrandRow,
    ToolCallRow,
)
from dobby.tools.base import in_one_line

from . import wording
from .context import Section, StoredMessage


@dataclass(frozen=True)
class StrandRecords:
    """Rows as they were in one transaction."""

    job: JobRow
    strand: StrandRow
    brief: BriefRow | None
    clauses: Sequence[ClauseRow]
    questions: Sequence[QuestionRow]
    decisions: Sequence[DecisionRow]
    commands: Sequence[CommandRow]  # not those meant for another agent
    sources: Sequence[SourceRow]
    actions: Sequence[ActionRow]
    notes: Sequence[NoteRow]  # running ones, newest first
    earlier: NoteRow | None  # the summary or handover that stands in for older messages
    messages: Sequence[MessageRow]
    calls: Mapping[str, ToolCallRow]  # by "message id:call id"


async def load_strand(session: AsyncSession, job: JobRow, strand: StrandRow) -> StrandRecords:
    async def rows[T](table: type[T], *order: object) -> Sequence[T]:
        query = select(table).where(table.job_id == job.id).order_by(*order)  # ty: ignore
        return (await session.scalars(query)).all()

    notes = (
        await session.scalars(
            select(NoteRow)
            .where(NoteRow.strand_id == strand.id)
            .order_by(NoteRow.created_at.desc(), NoteRow.id.desc())
        )
    ).all()
    messages = await session.scalars(
        select(MessageRow)
        .where(MessageRow.strand_id == strand.id, MessageRow.superseded.is_(False))
        .order_by(MessageRow.position)
    )
    calls = await session.scalars(select(ToolCallRow).where(ToolCallRow.strand_id == strand.id))
    commands = await session.scalars(
        select(CommandRow)
        .where(
            CommandRow.job_id == job.id,
            CommandRow.status == CommandStatus.APPLIED,
            or_(CommandRow.strand_id.is_(None), CommandRow.strand_id == strand.id),
        )
        .order_by(CommandRow.at)
    )
    return StrandRecords(
        job=job,
        strand=strand,
        brief=await session.scalar(
            select(BriefRow)
            .where(BriefRow.job_id == job.id)
            .order_by(BriefRow.version.desc())
            .limit(1)
        ),
        clauses=await rows(ClauseRow, ClauseRow.number),
        questions=await rows(QuestionRow, QuestionRow.number),
        decisions=await rows(DecisionRow, DecisionRow.at),
        commands=commands.all(),
        sources=await rows(SourceRow, SourceRow.number),
        actions=await rows(ActionRow, ActionRow.proposed_at),
        notes=[note for note in notes if note.kind == NoteKind.RUNNING],
        earlier=next((note for note in notes if note.kind != NoteKind.RUNNING), None),
        messages=messages.all(),
        calls={f"{call.message_id}:{call.call_id}": call for call in calls},
    )


def state_of(
    records: StrandRecords,
    limits: EffectiveLimits,
    deliverables: Sequence[Deliverable],
    *,
    now: datetime,
    zone: str,
    advice: str,
) -> dict[str, Section]:
    """The inputs of the prompt `state`. What was agreed has no `reopen`: it is never shortened."""
    decided = [
        wording.decisions(records.decisions),
        wording.actions(records.actions),
    ]
    return {
        "today": Section(wording.moment(now, zone)),
        "request": Section(""),  # the first message has it
        "assignment": Section(
            records.strand.assignment if records.strand.role != StrandRole.LEAD else ""
        ),
        "brief": Section(wording.brief(records.brief, records.clauses)),
        "limits": Section(wording.limits(limits, zone)),
        "corrections": Section(wording.corrections(records.commands, records.clauses)),
        "decisions": Section("\n".join(filter(None, decided))),
        "questions": Section(wording.questions(records.questions)),
        "advice": Section(advice, reopen="advice"),
        "deliverables": Section(wording.deliverables(deliverables)),
        "sources": Section(wording.sources(records.sources), reopen="sources"),
        "notes": Section("\n".join(f"- {note.text}" for note in records.notes), reopen="notes"),
    }


def conversation(records: StrandRecords) -> list[StoredMessage]:
    """The messages that still count, after whatever stands in for the older ones."""
    stored = []
    if records.earlier is not None:
        earlier = {"role": "user", "content": records.earlier.text}
        stored.append(StoredMessage(earlier, is_summary=True))
    turn = ""
    for message in records.messages:
        if message.role == "assistant":
            turn = message.id
        call = records.calls.get(f"{turn}:{message.raw.get('tool_call_id')}")
        if message.role == "tool" and call is not None:
            label = f"{call.tool}{_subject(call)}"
            stored.append(StoredMessage(message.raw, recall_id=call.id, label=label))
        else:
            stored.append(StoredMessage(message.raw, model=message.model))
    return stored


def _subject(call: ToolCallRow) -> str:
    """What the call was about, so that a pointer to it still means something."""
    about = call.data.get("title") or next(
        (value for value in call.arguments.values() if isinstance(value, str) and value), ""
    )
    return f" “{in_one_line(str(about), 80)}”" if about else ""
