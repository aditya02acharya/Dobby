"""Working out what a request asks for, and agreeing on it before the work starts.

Limits that the request states narrow those of the job: the strictest holds. There is one
exception. Money, working time and the deadline are amounts that a person sets on purpose, so
when somebody has set one for this job after sending the request, that later word holds and
the request's is recorded as replaced. `jobs.terms` does the same once the brief exists.
"""

import logging
import re
from collections.abc import Sequence
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.actions.limits import brief_layer
from dobby.contract import (
    Clause,
    ClauseOrigin,
    CommandKind,
    CommandStatus,
    DeliverableKind,
    JobMode,
    Phase,
    SpendPurpose,
)
from dobby.core.errors import Invalid
from dobby.gateway.errors import InvalidAnswer
from dobby.gateway.types import ModelCall
from dobby.jobs.terms import AMOUNTS
from dobby.prompts.schemas import Triage, WantedClause, WantedDeliverable
from dobby.prompts.stated_limits import ReadLimits, read_limits
from dobby.store.tables import (
    BriefRow,
    ClauseRow,
    CommandRow,
    DecisionRow,
    FileRow,
    JobFileRow,
    JobRow,
    QuestionRow,
)

from . import wording
from .helper import with_helper
from .kit import Hold
from .timekeeping import time_allows
from .waiting import has_blocking_question, wait_for_decisions

log = logging.getLogger(__name__)

_ANSWER_FILE = "answer.md"
_MOST_QUESTIONS = 2
_ENFORCED = "The server enforces this limit."


async def triage(hold: Hold, job: JobRow) -> None:
    await hold.say("Reading the request")
    request = await _request(hold, job)
    found = await _ask(hold, job, request)
    zone = ZoneInfo((await hold.kit.preferences.get()).timezone)
    limits = read_limits(found.limits, request, zone, now=hold.kit.clock.now())
    limits, replaced = await _without_replaced(hold, limits)
    async with hold.write() as (session, row):
        await _store(hold, session, row, request, found, limits)
        for words, who in replaced:
            text = f"The request's limit “{words}” does not apply."
            why = f"{who} set this limit for the job afterwards, and the later word holds."
            await _decide(hold, session, text, why)


async def agree(hold: Hold) -> None:
    """Between triage and work: plan the checks, and wait if nothing can start without an answer."""
    await hold.kit.checks.plan(hold.job_id)
    async with hold.write() as (session, job):
        blocked = await has_blocking_question(session, job.id)
        if not blocked:
            await hold.enter(session, job, Phase.WORK)
    if blocked and await time_allows(hold, job):
        await wait_for_decisions(hold)


async def _request(hold: Hold, job: JobRow) -> str:
    """With what the person added before anybody had read it."""
    async with hold.kit.database.session() as session:
        added = await session.scalars(
            select(CommandRow)
            .where(
                CommandRow.job_id == job.id,
                CommandRow.kind == CommandKind.STEER,
                CommandRow.status == CommandStatus.APPLIED,
            )
            .order_by(CommandRow.at)
        )
        return "\n\n".join([job.request, *(f"Added later: {each.text}" for each in added)])


async def _without_replaced(
    hold: Hold, limits: ReadLimits
) -> tuple[ReadLimits, list[tuple[str, str]]]:
    """Without the amounts that a person has set for this job since they sent the request. Those
    are returned too, as the words of the request and the name of that person."""
    changes = await hold.kit.events.read(0, job_id=hold.job_id)
    later = {
        change["field"]: event.actor
        for event in changes
        if event.type == "limits.changed"
        for change in event.data.get("changes", [])
        if change["field"] in AMOUNTS
    }
    kept = [each for each in limits.kept if each[1] not in later]
    replaced = [(limit.words, later[field]) for limit, field, _ in limits.kept if field in later]
    return ReadLimits(kept, limits.refused), replaced


async def _ask(hold: Hold, job: JobRow, request: str) -> Triage:
    kit = hold.kit
    zone = (await kit.preferences.get()).timezone
    values = {
        "today": wording.moment(kit.clock.now(), zone),
        "request": request,
        "files": await _files(hold),
        "limits": wording.limits(await kit.policy.effective(job.id), zone),
        "preferences": await kit.memory.preferences(job.id),
    }

    async def ask(model: str, _: int) -> Triage:
        prompt = kit.prompts.render("triage", model=model, **values)
        await kit.prompts.record(job.id, prompt)
        call = ModelCall(
            model_ref=model,
            system=prompt.text,
            messages=prompt.messages(),
            purpose=SpendPurpose.TRIAGE,
            job_id=job.id,
        )
        return await kit.models.structured(call, Triage)

    try:
        return await with_helper(hold, job.model, ask)
    except InvalidAnswer as error:
        # The request itself is the best brief there is then, and the person can correct it.
        log.warning("Triage of %s gave no usable answer: %s", job.id, error.message)
        return Triage(
            mode=JobMode.SUBSTANTIAL,
            title=job.title,
            deliverables=[WantedDeliverable(kind=DeliverableKind.DOCUMENT, title=job.title)],
            clauses=[WantedClause(text=request, origin="stated", how_checked="")],
        )


async def _files(hold: Hold) -> str:
    async with hold.kit.database.session() as session:
        files = await session.scalars(
            select(FileRow).join(JobFileRow).where(JobFileRow.job_id == hold.job_id)
        )
        return "\n".join(
            f"- {file.name} ({file.media_type}, {file.size_bytes:,} bytes)" for file in files
        )


async def _promise(hold: Hold, session: AsyncSession, found: Triage) -> None:
    """The files the result will consist of, without content yet."""
    service = hold.kit.deliverables
    if found.mode == JobMode.DIRECT:
        title = found.title or "Answer"
        await service.add(session, hold.job_id, DeliverableKind.ANSWER, title, _ANSWER_FILE)
        return
    wanted = dict.fromkeys((each.kind, each.title) for each in found.deliverables)
    for kind, title in wanted or [(DeliverableKind.DOCUMENT, found.title)]:
        await service.add(session, hold.job_id, kind, title)


async def _store(
    hold: Hold,
    session: AsyncSession,
    job: JobRow,
    request: str,
    found: Triage,
    limits: ReadLimits,
) -> None:
    """All of it or nothing, so that a triage that is repeated after a crash leaves no traces."""
    events, now = hold.kit.events, hold.kit.clock.now()
    job.mode = found.mode
    job.updated_at = now
    # Every run of standing work keeps the name that its person gave it.
    if found.title and found.title != job.title and job.standing_id is None:
        job.title = found.title
        await events.append(session, job.id, "job.title", {"title": job.title})
    await _promise(hold, session, found)
    clauses = await _add_clauses(session, job, found, limits)
    await _add_limits(hold, session, job, request, clauses, limits)
    # Blocking ones first, if a model asks more than it was told to.
    for asked in sorted(found.questions, key=lambda each: not each.blocking)[:_MOST_QUESTIONS]:
        question = QuestionRow(
            job_id=job.id,
            text=asked.text,
            why=asked.why,
            options=asked.options,
            blocking=asked.blocking,
            assumption=asked.assumption,
            asked_at=now,
        )
        session.add(question)
        data = {"question_id": question.id, "blocking": asked.blocking}
        await events.append(session, job.id, "question.asked", data)
    if found.mode == JobMode.SUBSTANTIAL:
        version = await session.scalar(
            select(func.max(BriefRow.version)).where(BriefRow.job_id == job.id)
        )
        brief = BriefRow(
            job_id=job.id,
            version=(version or 0) + 1,
            purpose=found.purpose,
            audience=found.audience,
            success=found.success,
            clauses=[Clause.model_validate(clause).model_dump(mode="json") for clause in clauses],
            author="agent",
            note="Read from the request.",
            created_at=now,
        )
        session.add(brief)
        await events.append(session, job.id, "brief.changed", {"version": brief.version})
    await hold.enter(session, job, Phase.BRIEF)


async def _add_clauses(
    session: AsyncSession, job: JobRow, found: Triage, limits: ReadLimits
) -> list[ClauseRow]:
    """What a person wrote into the brief meanwhile comes first. Then what the request says."""
    query = select(ClauseRow).where(ClauseRow.job_id == job.id).order_by(ClauseRow.number)
    clauses = list(await session.scalars(query))
    if found.mode == JobMode.DIRECT:
        return clauses

    def add(text: str, origin: ClauseOrigin, how_checked: str, *, required: bool = True) -> None:
        clause = ClauseRow(
            job_id=job.id,
            number=max((clause.number for clause in clauses), default=0) + 1,
            text=" ".join(text.split()),
            origin=origin,
            required=required,
            how_checked=how_checked,
        )
        session.add(clause)
        clauses.append(clause)

    for wanted in found.clauses:
        if wanted.text:
            add(wanted.text, ClauseOrigin(wanted.origin), wanted.how_checked)
    for limit, _, _ in limits.kept:
        if _line_with(limit.words, clauses) is None:
            # Nothing in the result could show that it was kept, so no check asks for it.
            add(limit.words, ClauseOrigin.STATED, _ENFORCED, required=False)
    return clauses


async def _add_limits(
    hold: Hold,
    session: AsyncSession,
    job: JobRow,
    request: str,
    clauses: Sequence[ClauseRow],
    limits: ReadLimits,
) -> None:
    problems = [(limit.words, why) for limit, why in limits.refused if _said(limit.words, request)]
    kept = []
    for limit, field, value in limits.kept:
        clause = _line_with(limit.words, clauses)
        clause_id = clause.id if clause else None
        try:
            brief_layer(field, value, clause_id)
        except Invalid as error:
            problems.append((limit.words, error.message))
            continue
        kept.append({"field": field, "value": value, "clause_id": clause_id})
    if kept:
        job.brief_limits = [*job.brief_limits, *kept]
        data = {"fields": [limit["field"] for limit in kept]}
        await hold.kit.events.append(session, job.id, "limits.changed", data)
    for words, why in problems:
        text = f"The limit “{words}” could not be read, so nothing enforces it."
        await _decide(hold, session, text, why)


async def _decide(hold: Hold, session: AsyncSession, text: str, why: str) -> None:
    now = hold.kit.clock.now()
    session.add(DecisionRow(job_id=hold.job_id, text=text, rationale=why, by="engine", at=now))
    await hold.kit.events.append(session, hold.job_id, "decision", {"text": text})


def _line_with(words: str, clauses: Sequence[ClauseRow]) -> ClauseRow | None:
    plain = _plain(words)
    return next((clause for clause in clauses if plain in _plain(clause.text)), None)


def _said(words: str, request: str) -> bool:
    return bool(_plain(words)) and _plain(words) in _plain(request)


def _plain(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold()))
