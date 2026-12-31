"""Loading what an agent is shown."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from dobby.contract import CheckStatus, CommandStatus, Guess, Look, StrandRole
from dobby.deliverables.looks.service import looks_read
from dobby.jobs.guesses import guesses_of
from dobby.sources.coverage import Reading, readings
from dobby.sources.material_rows import Item, items_of
from dobby.sources.quotable import why_gone, withdrawn
from dobby.store.tables import (
    ActionRow,
    BriefRow,
    CheckRow,
    ChoiceRow,
    ClaimRow,
    ClauseRow,
    CommandRow,
    ConflictRow,
    CutRow,
    DecisionRow,
    FactRow,
    JobFileRow,
    JobRow,
    MessageKind,
    MessageRow,
    NoteRow,
    OutcomeRow,
    QuestionRow,
    RoundRow,
    SourceRow,
    StrandRow,
    ToolCallRow,
)

from .routing import came_back
from .stall import SAYS_ONLY_DONE
from .trail import Call
from .view import Stored

_CALLS = 1_000  # the newest; `recall` finds the others


@dataclass(frozen=True)
class Agreed:
    """What binds an agent, as the rows were in one transaction."""

    job: JobRow
    strand: StrandRow
    brief: BriefRow | None
    clauses: Sequence[ClauseRow]
    choices: Sequence[ChoiceRow]
    commands: Sequence[CommandRow]  # not those meant for another agent
    told: Sequence[str]  # what an assistant was told while it worked, word for word
    questions: Sequence[QuestionRow]
    material: Sequence[Item]  # without what this agent may not read


@dataclass(frozen=True)
class StrandRecords(Agreed):
    """Everything an opening is made of."""

    read: Mapping[str, Reading]  # how much of the material, by letter
    looks: Mapping[str, Look]  # of what is there for its look, by letter
    sources: Sequence[SourceRow]
    decisions: Sequence[DecisionRow]
    actions: Sequence[ActionRow]
    guesses: Sequence[Guess]
    checks: Sequence[CheckRow]  # that failed, or whose gap somebody accepted
    claims: Sequence[ClaimRow]
    facts: Sequence[FactRow]
    conflicts: Sequence[ConflictRow]  # still open
    rounds: Sequence[RoundRow]
    outcomes: Mapping[int, OutcomeRow]  # by round
    assistants: Sequence[StrandRow]  # of this round
    notes: Sequence[NoteRow]
    calls: Sequence[Call]  # of this agent, oldest first
    earlier_calls: int  # that came before those and would have a line too


@dataclass(frozen=True)
class View:
    """What an agent has in view: the last cut, and every message from its `tail_from` on."""

    cut: CutRow | None
    opening: Stored | None
    messages: Sequence[Stored]


async def load_agreed(session: AsyncSession, job: JobRow, strand: StrandRow) -> Agreed:
    is_lead = strand.role == StrandRole.LEAD
    mine = or_(CommandRow.strand_id.is_(None), CommandRow.strand_id == strand.id, came_back(job.id))
    if not is_lead:  # what was said since is in `told`
        mine = CommandRow.strand_id.is_(None) & (CommandRow.applied_at < strand.created_at)
    commands = await session.scalars(
        select(CommandRow)
        .where(
            CommandRow.job_id == job.id,
            CommandRow.status == CommandStatus.APPLIED,
            mine,
        )
        .order_by(CommandRow.number)
    )
    words = await session.scalars(
        select(MessageRow.raw)
        .where(MessageRow.strand_id == strand.id, MessageRow.kind == MessageKind.WORD)
        .order_by(MessageRow.position)
    )
    items = await items_of(session, job.id)
    letters = {each.letter for each in items} - set((await _out_of_reach(session, strand)).values())
    return Agreed(
        job=job,
        strand=strand,
        brief=await session.scalar(
            select(BriefRow)
            .where(BriefRow.job_id == job.id)
            .order_by(BriefRow.version.desc())
            .limit(1)
        ),
        clauses=await _of_job(session, job.id, ClauseRow, ClauseRow.number),
        choices=await _of_job(session, job.id, ChoiceRow, ChoiceRow.number),
        commands=commands.all(),
        told=[] if is_lead else [raw["content"] for raw in words],
        questions=await _of_job(session, job.id, QuestionRow, QuestionRow.number),
        material=[item for item in items if item.letter in letters],
    )


async def load_strand(session: AsyncSession, job: JobRow, strand: StrandRow) -> StrandRecords:
    async def rows[T](table: type[T], *order: object) -> Sequence[T]:
        return await _of_job(session, job.id, table, *order)

    agreed = await load_agreed(session, job, strand)
    out_of_reach = await _out_of_reach(session, strand)
    checks = await session.scalars(
        select(CheckRow)
        .where(
            CheckRow.job_id == job.id,
            CheckRow.status.in_((CheckStatus.FAILED, CheckStatus.WAIVED)),
        )
        .order_by(CheckRow.created_at, CheckRow.id)
    )
    heavy = (RoundRow.clauses, RoundRow.answers, RoundRow.locks, RoundRow.facts, RoundRow.checks)
    rounds = await session.scalars(
        select(RoundRow)
        .where(RoundRow.job_id == job.id)
        .order_by(RoundRow.number)
        .options(*map(defer, heavy))
    )
    assistants = await session.scalars(
        select(StrandRow)
        .where(
            StrandRow.job_id == job.id,
            StrandRow.role == StrandRole.ASSISTANT,
            StrandRow.round == job.round,
        )
        .order_by(StrandRow.created_at, StrandRow.id)
    )
    notes = await session.scalars(
        select(NoteRow)
        .where(NoteRow.strand_id == strand.id)
        .order_by(NoteRow.created_at, NoteRow.id)
    )
    calls, gone = await _calls(session, strand.id), await withdrawn(session, job.id)
    return StrandRecords(
        **vars(agreed),
        read=await readings(session, job.id, agreed.material),
        looks=await looks_read(session, agreed.material),
        sources=[
            source
            for source in await rows(SourceRow, SourceRow.number)
            if source.file_id not in out_of_reach
        ],
        decisions=await rows(DecisionRow, DecisionRow.at),
        actions=await rows(ActionRow, ActionRow.proposed_at),
        guesses=await guesses_of(session, job.id),
        checks=checks.all(),
        claims=await rows(ClaimRow, ClaimRow.number),
        facts=await rows(FactRow, FactRow.key),
        conflicts=[
            each for each in await rows(ConflictRow, ConflictRow.created_at) if not each.resolved
        ],
        rounds=rounds.all(),
        outcomes={each.round: each for each in await rows(OutcomeRow, OutcomeRow.round)},
        assistants=assistants.all(),
        notes=[note for note in notes if gone.keys().isdisjoint(note.refs)],
        calls=calls,
        earlier_calls=await _before(session, strand.id, calls),
    )


async def _of_job[T](
    session: AsyncSession, job_id: str, table: type[T], *order: object
) -> Sequence[T]:
    query = select(table).where(table.job_id == job_id).order_by(*order)  # ty: ignore
    return (await session.scalars(query)).all()


async def _out_of_reach(session: AsyncSession, strand: StrandRow) -> dict[str | None, str]:
    """Files that nobody reads any more, or that an assistant was not given, with their letters."""
    rows = await session.scalars(select(JobFileRow).where(JobFileRow.job_id == strand.job_id))
    given = strand.materials
    return {
        row.file_id: row.letter
        for row in rows
        if (given and row.letter not in given) or why_gone(row)
    }


async def _calls(session: AsyncSession, strand_id: str) -> list[Call]:
    """Without what they brought: in a long job that is more than fits into memory at ease."""
    row = ToolCallRow
    found = await session.execute(
        select(
            row.number, row.step, row.tool, row.about, row.state, row.error,
            func.length(row.result),
        )
        .where(row.strand_id == strand_id)
        .order_by(row.number.desc())
        .limit(_CALLS)
    )  # fmt: skip
    return [Call(*each) for each in found][::-1]


async def _before(session: AsyncSession, strand_id: str, calls: Sequence[Call]) -> int:
    if len(calls) < _CALLS:
        return 0
    row = ToolCallRow
    query = select(func.count()).where(
        row.strand_id == strand_id,
        row.number < calls[0].number,
        row.tool.not_in(SAYS_ONLY_DONE),
    )
    return await session.scalar(query) or 0


# --- the view -----------------------------------------------------------------------------------


async def load_view(session: AsyncSession, strand_id: str) -> View:
    cut = await session.scalar(
        select(CutRow).where(CutRow.strand_id == strand_id).order_by(CutRow.number.desc()).limit(1)
    )
    found = await session.scalars(
        select(MessageRow)
        .where(
            MessageRow.strand_id == strand_id,
            MessageRow.position >= (cut.tail_from if cut else 0),
        )
        .order_by(MessageRow.position)
    )
    rows = found.all()
    turns = [row.id for row in rows if row.role == "assistant"]
    calls = {
        (message_id, call_id): (number, source)
        for message_id, call_id, number, source in await session.execute(
            select(
                ToolCallRow.message_id,
                ToolCallRow.call_id,
                ToolCallRow.number,
                ToolCallRow.data["source"].as_string(),
            ).where(ToolCallRow.message_id.in_(turns))
        )
    }
    opening, messages, turn = None, [], ""
    for row in rows:
        if row.role == "assistant":
            turn = row.id
        number, source = calls.get((turn, row.raw.get("tool_call_id")), (0, None))
        stored = Stored(
            raw=row.raw,
            kind=row.kind,
            position=row.position,
            tokens=row.tokens,
            step=row.step,
            model=row.model,
            ref=f"r{number}" if number else "",
            source=f"source {source}" if source else "",
        )
        if cut and row.id == cut.opening_id:
            opening = stored
        else:
            messages.append(stored)
    return View(cut, opening, messages)


async def latest_message(session: AsyncSession, strand_id: str) -> MessageRow | None:
    return await session.scalar(
        select(MessageRow)
        .where(MessageRow.strand_id == strand_id)
        .order_by(MessageRow.position.desc())
        .limit(1)
    )
