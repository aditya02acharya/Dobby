"""Applying `stall` to a job: what counts as progress, and what is done when there is none."""

from collections.abc import Sequence
from itertools import groupby

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import CheckStatus, Phase, Stall
from dobby.core.canonical import fingerprint
from dobby.store.tables import (
    CheckRow,
    ClaimRow,
    DecisionRow,
    DeliverableRow,
    DeliverableVersionRow,
    MessageKind,
    MilestoneRow,
    SourceRow,
    StrandRow,
    ToolCallRow,
)

from .compaction import start_afresh
from .kit import MAX_REPAIRS, Hold
from .log import tell
from .stall import PATIENCE, RESPONSES, Level, Position, next_level, obstacle
from .waiting import wait_for_decisions

_LOOK_BACK = 12  # steps


async def progress_made(session: AsyncSession, job_id: str) -> int:
    """How much there is that a person would call a result. It never goes down."""
    counts = [
        select(func.count()).select_from(SourceRow).where(SourceRow.job_id == job_id),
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


async def moving_again(hold: Hold) -> None:
    """After a step that brought something new."""
    async with hold.write() as (session, job):
        job.progress_step = job.step
        if job.stall_level:
            job.stall_level = job.stall_step = 0
            job.stall = None
            await hold.kit.events.append(session, job.id, "stall.left", {"step": job.step})


async def react(hold: Hold, strand: StrandRow) -> None:
    """After a step that brought nothing new: answer that one level more firmly each time."""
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
    tools = [call.tool for call in calls]
    why = obstacle(position, tools)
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
            job.repairs = MAX_REPAIRS  # sending it back would only repeat what did not help
            await hold.enter(session, job, Phase.CHECK)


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
