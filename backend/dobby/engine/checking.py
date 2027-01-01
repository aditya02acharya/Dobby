"""The check phase: find out what is wrong, let the agent repair it, and hand over to the gate."""

import re
from collections.abc import Mapping, Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.checks.kinds.pages import MEND_FIRST
from dobby.contract import Check, CheckMethod, CheckStatus, Deliverable, Phase, StrandRole
from dobby.core.errors import Conflict
from dobby.deliverables.formats import is_page
from dobby.store.tables import (
    CheckRow,
    DeliverableRow,
    JobRow,
    MessageKind,
    MessageRow,
    StrandRow,
    StrandStatus,
    ToolCallRow,
    ToolCallState,
)
from dobby.tools.finishing import Submit, words_name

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
from .waiting import carry_out_what_was_approved, has_file_to_send, wait_for_decisions

_OUTAGES = 3  # waited out before the result goes out with a check that could not be made
# "2: ", "2. ", "1, 3: ", and with the marks of other scripts; but not "2.5 euros" or "2027-03"
_NUMBERED = re.compile(
    r"\W*\d+(?:\s*[,\u3001\uff0c]\s*\d+)*\s*[.):\uff0e\uff09\uff1a\u2013\u2014-](?!\d)\s*"
)
_READABLE = ("text", "table", "log")  # kinds of proof that are words


async def check(hold: Hold, job: JobRow) -> None:
    """Afterwards the job is either done or back at work with the failures in words.

    When somebody is to be asked about sending a file, only what does not depend on the sending is
    checked first. They are asked when that is done, and the rest comes after they have decided.
    """
    await carry_out_what_was_approved(hold)
    before_sending = (
        job.closing_steps is None and await _time_remains(hold) and await has_file_to_send(hold)
    )
    await read_rules(hold)  # those that no model could list, or that came as the work began
    await hold.say("Checking the result against the brief")
    checks = await hold.kit.checks.run(
        hold.job_id,
        patient=job.outages < _OUTAGES,
        may_wait=job.closing_steps is None,  # nobody is asked for more at the end
        again=await _left_as_it_was(hold),
        before_sending=before_sending,
    )
    await _keep_reasons(hold, checks)
    if await _has_mail(hold):
        return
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
        failed = list(filter(_can_be_repaired, checks))
        small = [] if job.repairs else list(filter(_is_worth_mending, checks))
        if failed or small:
            await _send_back(hold, strand, [*failed, *small])
            return
    await _put_words_first(hold, checks)
    if before_sending:
        await _ask_to_send(hold, strand)
        return
    async with hold.write() as (session, row):
        await end_strands(session, row.id, StrandStatus.DONE, at=hold.kit.clock.now())
        why = await ended_by(session, row)
    made = await hold.kit.digests.make(hold.job_id, why)
    if await _has_mail(hold):  # a model can take minutes over it
        return
    try:
        await hold.kit.gate.decide(hold.job_id, epoch=hold.lease.epoch, ended_by=why, made=made)
    except Conflict as error:
        raise LeaseLost(hold.job_id) from error
    # The gate has reported what still waited for a decision. From here on it cannot be decided.
    await hold.kit.actions.void_open(hold.job_id, ENDED)


async def _ask_to_send(hold: Hold, strand: StrandRow) -> None:
    """The files have been looked at. What follows is work again: the agent hears of the decision
    before it hands in."""
    outdated = await hold.kit.actions.void_outdated(hold.job_id)
    has_to_propose = outdated and await news.pass_on(hold, strand.id)
    async with hold.write() as (session, job):
        await hold.enter(session, job, Phase.WORK)
    if not has_to_propose:  # the file that it mended after it proposed to send it
        await wait_for_decisions(hold, files_are_checked=True)


async def _has_mail(hold: Hold) -> bool:
    """Whether the person said something meanwhile, which comes first."""
    async with hold.kit.database.session() as session:
        return bool(await received(session, hold.job_id))


def _can_be_repaired(check: Check) -> bool:
    """Not what a person accepted before, nor what was judged twice as it is."""
    failed = check.status == CheckStatus.FAILED and check.required
    return failed and check.accepted_in is None and not check.judged_again


def _is_worth_mending(check: Check) -> bool:
    """It passed, and the reviewer named something small. That goes back once in a round of
    repairs, and keeps nothing from being handed over."""
    passed = check.status == CheckStatus.PASSED
    return passed and any(proof.label == MEND_FIRST for proof in check.proofs)


async def _put_words_first(hold: Hold, checks: Sequence[Check]) -> None:
    """A page that could not be made right is not what the person gets first, when the agent has
    written its words as well. Once it is right, it comes first again."""
    broken = {
        each.deliverable_id
        for each in checks
        if each.status == CheckStatus.FAILED and each.accepted_in is None
    }
    files = await hold.kit.deliverables.of_job(hold.job_id)
    written = {each.filename: each for each in files if each.current_version}
    for page in files:
        words = written.get(words_name(page.filename))
        if words is None or page.base or not is_page(page.kind, page.filename):
            continue
        if (words.same_as or words.id) != (page.same_as or page.id):
            await hold.kit.deliverables.same(hold.job_id, words.id, page.id)
        first = words if page.id in broken else page
        await hold.kit.deliverables.put_first(hold.job_id, first.id)


async def _left_as_it_was(hold: Hold) -> set[str]:
    """Reviews that failed, and for which the agent changed nothing before it handed in again. They
    are judged once more by somebody who does not know its reason."""
    standing = await hold.kit.checks.list(hold.job_id)
    async with hold.write() as (session, job):
        if not job.repairs:
            return set()
        handed_in = await _handed_in(session, job.id)
        if handed_in is None or handed_in.finished_at is None:
            return set()
        return {
            check.id
            for check in standing
            if check.method == CheckMethod.REVIEW
            and _can_be_repaired(check)
            and check.ran_at is not None
            and check.ran_at < handed_in.finished_at
        }


async def _handed_in(session: AsyncSession, job_id: str) -> ToolCallRow | None:
    """The last time that the lead submitted."""
    return await session.scalar(
        select(ToolCallRow)
        .join(StrandRow, StrandRow.id == ToolCallRow.strand_id)
        .where(
            ToolCallRow.job_id == job_id,
            StrandRow.role == StrandRole.LEAD,
            ToolCallRow.tool == Submit.name,
            ToolCallRow.state == ToolCallState.DONE,
        )
        .order_by(ToolCallRow.number.desc())
        .limit(1)
    )


async def _keep_reasons(hold: Hold, checks: Sequence[Check]) -> None:
    """Why the agent left a finding as it is stays with it, as long as the check still finds it.

    Only when handing in was the last thing it did. If it went on and was cut off, its reasons are
    about what it had been told before that, and about the work as it was.
    """
    async with hold.write() as (session, job):
        handed_in = await _handed_in(session, job.id) if job.repairs else None
        if handed_in is None or not (left := str(handed_in.data.get("left") or "")):
            return
        turn = await session.get_one(MessageRow, handed_in.message_id)
        if await session.scalar(
            select(MessageRow.id)
            .where(
                MessageRow.strand_id == turn.strand_id,
                MessageRow.role == "assistant",
                MessageRow.position > turn.position,
            )
            .limit(1)
        ):
            return
        filenames = {
            row.id: row.filename
            for row in await session.scalars(
                select(DeliverableRow).where(DeliverableRow.job_id == job.id)
            )
        }
        headings = {
            check.id: heading(check, filenames)
            for check in checks
            if check.status in (CheckStatus.FAILED, CheckStatus.COULD_NOT_RUN)
        }
        numbers = await _numbers(session, turn, headings)
        for check_id, name in headings.items():
            reasons = [_reason(e, numbers.get(check_id, ""), name) for e in left.splitlines()]
            if why := " ".join(filter(None, reasons)):
                (await session.get_one(CheckRow, check_id)).objection = why


async def _numbers(
    session: AsyncSession, turn: MessageRow, headings: Mapping[str, str]
) -> dict[str, str]:
    """Which number each check had when its finding was last sent back before this turn."""
    news = await session.scalars(
        select(MessageRow)
        .where(
            MessageRow.strand_id == turn.strand_id,
            MessageRow.kind == MessageKind.NEWS,
            MessageRow.position < turn.position,
        )
        .order_by(MessageRow.position.desc())
    )
    for message in news:
        told = str(message.raw["content"])
        lines = {
            check_id: re.search(rf"^(\d+)\. {re.escape(name)}: ", told, re.MULTILINE)
            for check_id, name in headings.items()
        }
        if any(lines.values()):
            return {check_id: line[1] for check_id, line in lines.items() if line}
    return {}


def _reason(line: str, number: str, heading: str) -> str:
    """What the line says about this finding. Empty when it is about another."""
    said, given = _plain(line), list[str]()
    if numbered := _NUMBERED.match(said):
        said, given = said[numbered.end() :], re.findall(r"\d+", numbered[0])
    named = re.match(rf"{re.escape(heading)}(?!\w)(?: in [^:]*)?\W*", said, re.IGNORECASE)
    if named:
        return said[named.end() :]
    return said if number in given else ""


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
            words=" and ".join(_words_wanted(failed, deliverables, job.repairs)),
            locked="\n".join(
                f"- {each.filename}: “{lock.text}”"
                for each in deliverables
                for lock in each.locked
                if not lock.removed
            ),
        )
        now = hold.kit.clock.now()
        await tell(session, strand, prompt.text, MessageKind.NEWS, step=job.step, at=now)


def _words_wanted(
    failed: Sequence[Check], deliverables: Sequence[Deliverable], attempt: int
) -> list[str]:
    """Before the last try: the files with the words of pages that may not be made right."""
    if attempt < MAX_REPAIRS:
        return []
    broken = {each.deliverable_id for each in failed if each.status == CheckStatus.FAILED}
    return [
        words_name(each.filename)
        for each in deliverables
        if each.id in broken and not each.base and is_page(each.kind, each.filename)
    ]


def heading(check: Check, filenames: Mapping[str, str]) -> str:
    """By which the agent can name it. `filenames` are those of the deliverables, by id."""
    where = filenames.get(check.deliverable_id or "", "")
    return _plain(f"{check.name} in {where}" if where else check.name)


def failures_text(failed: Sequence[Check], deliverables: Sequence[Deliverable]) -> str:
    """Exactly what the checks said, with their proof, so that the agent need not guess."""
    names = {each.id: each.filename for each in deliverables}
    parts = []
    for number, each in enumerate(failed, 1):
        # On one line: the name of a file in a project may break it, and go on like words of ours.
        said = _plain(each.summary)
        lines = [f"{number}. {heading(each, names)}: {said}"]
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
