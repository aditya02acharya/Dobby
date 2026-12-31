"""Applying `stall` to a job: what counts as progress, and what is done when there is none."""

from collections.abc import Sequence
from itertools import groupby

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import CheckStatus, Stall
from dobby.core.canonical import fingerprint
from dobby.store.tables import (
    CheckRow,
    ClaimRow,
    CommandRow,
    DecisionRow,
    DeliverableRow,
    DeliverableVersionRow,
    MessageKind,
    MilestoneRow,
    StrandRow,
    ToolCallRow,
    ToolCallState,
)

from .compaction import start_afresh
from .ending import begin
from .kit import Hold
from .log import tell
from .silence import remind
from .stall import PATIENCE, RESPONSES, UNWRITTEN, Level, Position, next_level, obstacle, repetition
from .waiting import wait_for_decisions

_LOOK_BACK = 12  # steps
_MAKES = (
    "cite", "write_deliverable", "edit_deliverable", "register_file", "record_fact",
    "record_conflict", "record_progress",
)  # fmt: skip
_SAYS_ONLY_DONE = (*_MAKES, "take_note", "open_point")  # what they return is about the call itself


async def anything_made(session: AsyncSession, job_id: str) -> int:
    """How much there is that a person would call a result. It never goes down. What was opened is
    not among it: reading is new, and nothing is made by it."""
    counts = [
        select(func.count()).select_from(ClaimRow).where(ClaimRow.job_id == job_id),
        # Neither is saying the same again.
        select(func.count(MilestoneRow.text.distinct())).where(MilestoneRow.job_id == job_id),
        # Storing the same content again and again is not progress.
        select(func.count(DeliverableVersionRow.sha256.distinct()))
        .join(DeliverableRow)
        .where(DeliverableRow.job_id == job_id),
        select(func.count())
        .select_from(CheckRow)
        .where(CheckRow.job_id == job_id, CheckRow.status == CheckStatus.PASSED),
    ]
    return sum([await session.scalar(count) or 0 for count in counts])


async def anything_new(session: AsyncSession, strand_id: str, step: int) -> bool:
    """Whether a call of this step came back with something this agent had not seen before."""
    calls = await session.scalars(
        select(ToolCallRow).where(
            ToolCallRow.strand_id == strand_id,
            ToolCallRow.step == step,
            ToolCallRow.state == ToolCallState.DONE,
            ToolCallRow.tool.not_in(_SAYS_ONLY_DONE),
        )
    )
    for call in calls.all():
        seen = select(ToolCallRow.id).where(
            ToolCallRow.strand_id == strand_id,
            ToolCallRow.number < call.number,
            ToolCallRow.result == call.result,
        )
        if await session.scalar(seen.limit(1)) is None:
            return True
    return False


async def moving_again(hold: Hold) -> None:
    """After a step that brought something new."""
    async with hold.write() as (session, job):
        job.progress_step = job.step
        if job.stall_level:
            job.stall_level = job.stall_step = 0
            job.stall = None
            await hold.kit.events.append(session, job.id, "stall.left", {"step": job.step})


async def react(hold: Hold, strand: StrandRow, *, progressed: bool) -> None:
    """After a step. One that brought nothing new is answered, more firmly each time. Many that
    brought something, of which nothing was written down, get one sentence."""
    if progressed:
        await _ask_to_write(hold, strand)
        return
    async with hold.write() as (session, job):
        calls = await _recent_calls(session, strand.id, job.step)
    position = Position(
        steps=_fingerprints(calls, job.step),
        since_progress=job.step - job.progress_step,
        level=Level(job.stall_level),
        since_reaction=job.step - job.stall_step if job.stall_level else 0,
    )
    level = next_level(position)
    if level == job.stall_level or await wait_for_decisions(hold):
        return  # there may be nothing left to do without the answer that is still missing
    concerned = repetition(position.steps) or position.since_progress
    why = obstacle(position, [call.tool for call in calls if call.step > job.step - concerned])
    if level == Level.FRESH_CONTEXT:
        await start_afresh(hold, strand, why)
    async with hold.write() as (session, job):
        now = hold.kit.clock.now()
        job.stall_level, job.stall_step = level, job.step
        since = job.stall["since"] if job.stall else now
        stall = Stall(
            since=since, steps=position.since_progress, obstacle=why, response=RESPONSES[level]
        )
        job.stall = stall.model_dump(mode="json")
        job.updated_at = now
        data = {"level": level.name.lower(), "obstacle": why, "steps": position.since_progress}
        await hold.kit.events.append(session, job.id, "stall.entered", data)
        if level in (Level.NUDGE, Level.CHANGE_APPROACH):
            prompt = hold.kit.prompts.render(
                "stall",
                model=job.model,
                pattern=why,
                tried=_tried(calls),
                must_change="yes" if level == Level.CHANGE_APPROACH else "",
            )
            await tell(session, strand, prompt.text, MessageKind.REMINDER, step=job.step, at=now)
        elif level == Level.STOP:
            text = f"Stopped looking for more: {why}"
            session.add(DecisionRow(job_id=job.id, text=text, rationale="", by="engine", at=now))
            await hold.kit.events.append(session, job.id, "decision", {"text": text})
            await begin(hold, session, job)


async def _ask_to_write(hold: Hold, strand: StrandRow) -> None:
    async with hold.write() as (session, job):
        made = await session.scalar(
            select(func.max(ToolCallRow.step)).where(
                ToolCallRow.strand_id == strand.id,
                ToolCallRow.state == ToolCallState.DONE,
                ToolCallRow.tool.in_(_MAKES),
            )
        )
        told = await session.scalar(
            select(func.max(CommandRow.applied_at_step)).where(CommandRow.job_id == job.id)
        )
        since = job.step - max(made or 0, told or 0)
        if since and since % UNWRITTEN == 0:
            await remind(hold, session, strand, "write_down", step=job.step)


async def _recent_calls(session: AsyncSession, strand_id: str, step: int) -> list[ToolCallRow]:
    rows = await session.scalars(
        select(ToolCallRow)
        .where(ToolCallRow.strand_id == strand_id, ToolCallRow.step > step - _LOOK_BACK)
        .order_by(ToolCallRow.step, ToolCallRow.id)
    )
    return list(rows)


def _fingerprints(calls: Sequence[ToolCallRow], step: int) -> list[str]:
    """One for each step, also for steps in which the agent only wrote text."""
    by_step = {
        number: fingerprint([call.fingerprint for call in made])
        for number, made in groupby(calls, key=lambda call: call.step)
    }
    first = min(by_step, default=step)
    return [by_step.get(number, "only text") for number in range(first, step + 1)]


def _tried(calls: Sequence[ToolCallRow]) -> str:
    lines = [f"- {call.tool} {_brief(call)}" for call in calls[-PATIENCE:]]
    return "\n".join(dict.fromkeys(lines))


def _brief(call: ToolCallRow) -> str:
    about = ", ".join(f"{key}: {str(value)[:80]}" for key, value in call.arguments.items())
    outcome = call.error or "brought nothing new"
    return f"({about}) → {outcome.splitlines()[0][:160]}"
