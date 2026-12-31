"""The check phase: find out what is wrong, let the agent repair it, and hand over to the gate."""

from collections.abc import Sequence

from sqlalchemy import select

from dobby.contract import Check, CheckMethod, CheckStatus, Deliverable, Phase, StrandRole
from dobby.core.errors import Conflict
from dobby.store.tables import (
    CheckRow,
    JobRow,
    MessageKind,
    StrandRow,
    StrandStatus,
    ToolCallRow,
    ToolCallState,
)
from dobby.tools.finishing import Submit

from . import news
from .agents import end_strands, lead_strand
from .ending import ended_by
from .forecast import time_left
from .inbox import received
from .kit import MAX_REPAIRS, Hold
from .lease import LeaseLost
from .leftovers import ENDED
from .log import tell
from .routing import has_news
from .rules import read_rules
from .waiting import carry_out_what_was_approved

_OUTAGES = 3  # waited out before the result goes out with a check that could not be made
_READABLE = ("text", "table", "log")  # kinds of proof that are words


async def check(hold: Hold, job: JobRow) -> None:
    """Afterwards the job is either done or back at work with the failures in words."""
    await carry_out_what_was_approved(hold)
    await read_rules(hold)  # those that no model could list, or that came as the work began
    await hold.say("Checking the result against the brief")
    checks = await hold.kit.checks.run(
        hold.job_id,
        patient=job.outages < _OUTAGES,
        may_wait=job.closing_steps is None,  # nobody is asked for more at the end
        again=await _left_as_it_was(hold),
    )
    async with hold.kit.database.session() as session:
        if await received(session, hold.job_id):
            return  # the person said something meanwhile, and that comes first
    strand = await lead_strand(hold)
    async with hold.kit.database.session() as session:
        is_new_work = await has_news(session, strand.id)
    if (job.repairs < MAX_REPAIRS or is_new_work) and await _time_remains(hold):
        if await news.pass_on(hold, strand.id):
            async with hold.write() as (session, row):
                if is_new_work:  # and not another attempt at the same
                    row.repairs, row.closing_steps = 0, None
                await hold.enter(session, row, Phase.WORK)
            return
        if failed := list(filter(_can_be_repaired, checks)):
            await _send_back(hold, strand, failed)
            return
    async with hold.write() as (session, row):
        await end_strands(session, row.id, StrandStatus.DONE, at=hold.kit.clock.now())
        why = await ended_by(session, row)
    try:
        await hold.kit.gate.decide(hold.job_id, epoch=hold.lease.epoch, ended_by=why)
    except Conflict as error:
        raise LeaseLost(hold.job_id) from error
    # The gate has reported what still waited for a decision. From here on it cannot be decided.
    await hold.kit.actions.void_open(hold.job_id, ENDED)


def _can_be_repaired(check: Check) -> bool:
    """Not what a person accepted before, nor what was judged twice as it is."""
    failed = check.status == CheckStatus.FAILED and check.required
    return failed and check.accepted_in is None and not check.judged_again


async def _left_as_it_was(hold: Hold) -> set[str]:
    """Reviews that failed, and for which the agent changed nothing before it handed in again. They
    are judged once more by somebody who does not know its reason, which is kept with them."""
    standing = await hold.kit.checks.list(hold.job_id)
    async with hold.write() as (session, job):
        if not job.repairs:
            return set()
        handed_in = await session.scalar(
            select(ToolCallRow)
            .join(StrandRow, StrandRow.id == ToolCallRow.strand_id)
            .where(
                ToolCallRow.job_id == job.id,
                StrandRow.role == StrandRole.LEAD,
                ToolCallRow.tool == Submit.name,
                ToolCallRow.state == ToolCallState.DONE,
            )
            .order_by(ToolCallRow.number.desc())
            .limit(1)
        )
        if handed_in is None or handed_in.finished_at is None:
            return set()
        left = {
            check.id
            for check in standing
            if check.method == CheckMethod.REVIEW
            and _can_be_repaired(check)
            and check.ran_at is not None
            and check.ran_at < handed_in.finished_at
        }
        for check_id in left:
            row = await session.get_one(CheckRow, check_id)
            row.objection = str(handed_in.data.get("report") or "")
    return left


async def _time_remains(hold: Hold) -> bool:
    limits = await hold.kit.policy.effective(hold.job_id)
    return not time_left(limits, 0, hold.kit.clock.now()).over


async def _send_back(hold: Hold, strand: StrandRow, failed: Sequence[Check]) -> None:
    deliverables = await hold.kit.deliverables.for_the_agent(hold.job_id)
    count = f"{len(failed)} check{'' if len(failed) == 1 else 's'}"
    await hold.say(f"Correcting what {count} found")
    async with hold.write() as (session, job):
        job.repairs += 1
        job.progress_step = job.step
        job.stall_level = job.stall_step = 0
        await hold.enter(session, job, Phase.WORK)
        prompt = hold.kit.prompts.render(
            "repair",
            model=job.model,
            failures=failures_text(failed, deliverables),
            attempt=str(job.repairs),
            attempts=str(MAX_REPAIRS),
            locked="\n".join(
                f"- {each.filename}: “{lock.text}”"
                for each in deliverables
                for lock in each.locked
                if not lock.removed
            ),
        )
        now = hold.kit.clock.now()
        await tell(session, strand, prompt.text, MessageKind.NEWS, step=job.step, at=now)


def failures_text(failed: Sequence[Check], deliverables: Sequence[Deliverable]) -> str:
    """Exactly what the checks said, with their proof, so that the agent need not guess."""
    names = {each.id: each.filename for each in deliverables}
    parts = []
    for number, each in enumerate(failed, 1):
        where = names.get(each.deliverable_id or "", "")
        # On one line: the name of a file in a project may break it, and go on like words of ours.
        said = _plain(each.summary)
        lines = [f"{number}. {each.name}{f' in {where}' if where else ''}: {said}"]
        for proof in each.proofs[:5]:
            if proof.kind not in _READABLE:
                continue
            new = _not_yet_said(proof.content[:1_500], said)
            if new:
                lines.append(f"   {proof.label}: {new.replace('\n', '\n   ')}")
                said += f" {_plain(new)}"
        parts.append("\n".join(lines))
    return "\n".join(parts)


def _not_yet_said(content: str, said: str) -> str:
    """A proof without the lines that the summary or an earlier proof already gave word for word."""
    lines = [line.strip() for line in content.splitlines()]
    return "\n".join(line for line in lines if line and _plain(line).rstrip("…") not in said)


def _plain(text: str) -> str:
    return " ".join(text.split())
