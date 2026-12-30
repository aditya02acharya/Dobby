"""Bringing the work to an end in time: a finish, a deadline or a standstill still leaves a file.

Assistants stop and hand over what they have. When a promised file is empty, or older than the
newest report, the lead gets a few steps for it, in a view that holds nothing but what was found.
They are paid from an amount that nothing else may use. After them come the checks.

What is left to do is worked out from the records, so the next worker goes on wherever this one
died.
"""

from dataclasses import replace

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import (
    DeliverableKind,
    Phase,
    SpendPurpose,
    StrandRole,
)
from dobby.core.errors import LimitReached
from dobby.core.tokens import shorten
from dobby.gateway.errors import ModelError, ModelNotAllowed
from dobby.store.tables import (
    ClaimRow,
    DeliverableRow,
    DeliverableVersionRow,
    JobRow,
    StrandRow,
    ToolCallState,
)
from dobby.tools.base import in_one_line
from dobby.tools.finishing import Submit, report_of
from dobby.tools.toolbox import Toolbox

from .agents import lead_strand
from .calls import run_calls
from .compaction import start_from
from .context import ContextTooSmall, beginning
from .crew import Crew
from .ending import NOT_BEGUN, StepSize, size_for
from .handover import ended_in_round
from .kit import UNKNOWN_WINDOW, Hold, ModelUnfit
from .log import open_calls
from .routing import assistants_at_work, note_seen
from .silence import TEXT_FILES, keep_text
from .turn import Equipped, ask, equip, room_for_steps

_MARGIN = 1.06  # the builder of the view leaves about this much free
_FOUND_SHARE, _REPORTS_SHARE, _FILES_SHARE = 0.2, 0.2, 0.15  # of the question
_TOOLS = frozenset(
    {
        "write_deliverable", "edit_deliverable", "register_file", "run_code", "read_file",
        "read_source", "recall", "submit",
    }
)  # fmt: skip
_MORE = "\n[There is more.]"
_NOT_WRITTEN_UP = "This was not written up in time. What was found so far, with its sources:"
_WHY_STOPPED = "The work was brought to an end."
_NO_USE_ASKING = (LimitReached, ModelError, ModelNotAllowed, ModelUnfit, ContextTooSmall)


async def close_step(hold: Hold, crew: Crew) -> None:
    """One step towards the checks. Afterwards the job is being checked, or this comes again."""
    lead = await lead_strand(hold)
    async with hold.write() as (session, job):
        busy = await assistants_at_work(session, job.id)
        unfinished = await open_calls(session, lead.id)
    await crew.stop([each.id for each in busy], _WHY_STOPPED)
    limits = await hold.kit.policy.effective(job.id)
    late = limits.deadline_at is not None and limits.deadline_at <= hold.kit.clock.now()
    not_begun = job.closing_steps == NOT_BEGUN and not unfinished
    if late or not (job.closing_steps or unfinished) or (not_begun and not await _is_missing(hold)):
        await _end(hold)
        return
    await hold.say("Writing down what there is")
    try:
        if not_begun:
            await _start(hold, job, lead)
        if await _step(hold, lead):
            await _end(hold)
    except _NO_USE_ASKING:  # nobody is asked at the end: what exists is checked
        await _end(hold)


async def _step(hold: Hold, lead: StrandRow) -> bool:
    """True when the lead has nothing more to write."""
    async with hold.write() as (session, job):
        calls = await open_calls(session, lead.id)
        if not calls:
            job.step += 1
            job.closing_steps = (job.closing_steps or 1) - 1
            await hold.kit.events.append(session, job.id, "step.started", {"step": job.step})
    agent = _small(await equip(hold, job, lead, "closing"), await size_for(hold, job))
    if calls:
        room = await room_for_steps(hold, agent)
    else:
        answered = await ask(hold, agent, SpendPurpose.CLOSING)
        async with hold.write() as (session, job):
            await note_seen(session, job, lead.id)
        calls, room = answered.calls, answered.room
        if not calls:
            await keep_text(hold, answered.said.text)
            return True
    done = await run_calls(hold, agent.turn, calls, room)
    return any(call.tool == Submit.name and call.state == ToolCallState.DONE for call in done)


def _small(agent: Equipped, size: StepSize) -> Equipped:
    """With the tools for writing only, and no more to read than the money that was kept allows."""
    box = agent.turn.box
    fewer = Toolbox(
        {name: tool for name, tool in box.by_name.items() if name in _TOOLS},
        [spec for spec in box.specs if spec.name in _TOOLS],
        box.prompts,
        box.left_out,
    )
    output = min(agent.model.max_output_tokens or size.answer, size.answer)
    enough = int((size.question + output) * _MARGIN)
    window = min(agent.model.context_tokens or UNKNOWN_WINDOW, enough)
    model = agent.model.model_copy(update={"context_tokens": window, "max_output_tokens": output})
    return replace(agent, model=model, turn=replace(agent.turn, box=fewer, window=window))


async def _is_missing(hold: Hold) -> bool:
    """Whether a promised file is empty, or older than the newest report."""
    async with hold.write() as (session, job):
        newest = await session.scalar(
            select(func.max(StrandRow.finished_at)).where(
                StrandRow.job_id == job.id, StrandRow.role == StrandRole.ASSISTANT
            )
        )
        written = await session.scalars(
            select(DeliverableVersionRow.created_at)
            .select_from(DeliverableRow)
            .outerjoin(
                DeliverableVersionRow,
                (DeliverableVersionRow.deliverable_id == DeliverableRow.id)
                & (DeliverableVersionRow.number == DeliverableRow.current_version),
            )
            .where(DeliverableRow.job_id == job.id)
        )
        return any(at is None or (newest is not None and at < newest) for at in written)


async def _start(hold: Hold, job: JobRow, lead: StrandRow) -> None:
    """A view with what was found and the files as they are, and nothing of the way there. Reports
    that the lead had before are in it again, because its conversation is not."""
    tokens = (await size_for(hold, job)).question
    async with hold.write() as (session, job):
        claims = await _claims(session, job.id)
        reports = await ended_in_round(session, job.id, job.round)
    share = int(tokens * _REPORTS_SHARE) // max(1, len(reports))
    parts = [
        "The work has been stopped, and this is what there is.",
        _titled("What was found", shorten("\n".join(claims), int(tokens * _FOUND_SHARE), _MORE)),
        *(
            f"Report of {in_one_line(each.title)}:\n" + beginning(report_of(each), share, each.id)
            for each in reports
        ),
        *await _files(hold, int(tokens * _FILES_SHARE)),
    ]
    await start_from(hold, lead, "\n\n".join(filter(None, parts)), [each.id for each in reports])


async def _files(hold: Hold, tokens: int) -> list[str]:
    written = [
        each for each in await hold.kit.deliverables.of_job(hold.job_id) if each.current_version
    ]
    share = tokens // max(1, len(written))
    return [
        f"{each.filename}, version {each.current_version}:\n"
        + shorten(await hold.kit.deliverables.text(hold.job_id, each.id), share, _MORE)
        for each in written
    ]


def _titled(title: str, text: str) -> str:
    return f"{title}:\n{text}" if text else ""


async def _claims(session: AsyncSession, job_id: str) -> list[str]:
    rows = await session.scalars(
        select(ClaimRow).where(ClaimRow.job_id == job_id).order_by(ClaimRow.number)
    )
    return [f"- {row.text} [^c{row.number}]" for row in rows]


async def _end(hold: Hold) -> None:
    """On to the checks. If nobody has written anything, code writes down what was found."""
    async with hold.kit.database.session() as session:
        claims = await _claims(session, hold.job_id)
        written = await session.scalar(
            select(DeliverableRow.id)
            .where(DeliverableRow.job_id == hold.job_id, DeliverableRow.current_version > 0)
            .limit(1)
        )
    if claims and written is None:
        await _store(hold, "\n".join([_NOT_WRITTEN_UP, "", *claims]))
    async with hold.write() as (session, job):
        job.closing_steps = 0
        await hold.enter(session, job, Phase.CHECK)


async def _store(hold: Hold, text: str) -> None:
    """In a promised text file, or in one of its own when only other files were promised."""
    deliverables = hold.kit.deliverables
    promised = await deliverables.of_job(hold.job_id)
    file = next((each for each in promised if each.filename.endswith(TEXT_FILES)), None)
    if file is None:
        kind = DeliverableKind.DOCUMENT
        file = await deliverables.create(hold.job_id, kind, "What was found", "what-was-found.md")
    await deliverables.write(hold.job_id, file.id, text.encode())
