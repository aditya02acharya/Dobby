"""Working out what a request asks for, and agreeing on it before the work starts.

Limits that the request states narrow those of the job: the strictest holds. There is one
exception. Money, working time and the deadline are amounts that a person sets on purpose, so
when somebody has set one for this job after sending the request, that later word holds and
the request's is recorded as replaced. `jobs.terms` does the same once the brief exists.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.actions.limits import brief_layer
from dobby.contract import (
    Clause,
    CommandKind,
    CommandStatus,
    DeliverableKind,
    JobMode,
    MaterialUse,
    Phase,
    SpendPurpose,
)
from dobby.core.errors import Invalid
from dobby.gateway.errors import InvalidAnswer
from dobby.gateway.types import ModelCall
from dobby.jobs.stated_limits import ReadLimits, read_limits
from dobby.jobs.terms import AMOUNTS
from dobby.learning.using import Choice
from dobby.prompts.schemas import Triage, WantedDeliverable
from dobby.sources.material_rows import Item, items_of
from dobby.sources.materials import infer_use
from dobby.sources.said import answered
from dobby.store.tables import (
    BriefRow,
    ClauseRow,
    CommandRow,
    DecisionRow,
    JobRow,
    QuestionRow,
)
from dobby.tools.files import file_line

from . import wording
from .first_brief import (
    Lines,
    Said,
    add_clauses,
    add_points,
    line_with,
    open_points,
    said_in,
    whole,
)
from .kit import Hold
from .promises import is_use_said, is_work, promises, suggested_uses
from .rules import read_rules

log = logging.getLogger(__name__)

_ANSWER_FILE = "answer.md"


@dataclass(frozen=True)
class _Reading:
    found: Triage
    limits: ReadLimits
    kept: list[Choice]  # the sentences kept for later jobs that it named


async def triage(hold: Hold, job: JobRow) -> None:
    await hold.say("Reading the request")
    said = await _read(hold, job)
    kept = await hold.kit.kept.choices(job.id)
    found = await _ask(hold, job, said.text, kept)
    zone = ZoneInfo((await hold.kit.preferences.get()).timezone)
    limits = read_limits(found.limits, said.text, zone, now=hold.kit.clock.now())
    limits, replaced = await _without_replaced(hold, limits)
    async with hold.write() as (session, row):
        await _store(hold, session, row, said, _Reading(found, limits, _named(found, kept)))
        for words, who in replaced:
            text = f"The request's limit “{words}” does not apply."
            why = f"{who} set this limit for the job afterwards, and the later word holds."
            await _decide(hold, session, text, why)


async def agree(hold: Hold) -> None:
    """Between triage and work: read the rules to be followed, and plan the checks.

    An open point stops nothing here, also when there is nothing to assume about it. The rest of
    the work goes on, and the job waits for the answer when it is handed in.
    """
    await read_rules(hold)
    await hold.kit.checks.plan(hold.job_id)
    async with hold.write() as (session, job):
        await hold.enter(session, job, Phase.WORK)


async def _read(hold: Hold, job: JobRow) -> Said:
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
        points = await _questions(session, job)
        return Said(
            job.request,
            tuple((each.id, each.text) for each in added),
            tuple(f"Asked “{each.text}”: {each.answer}" for each in answered(points)),
        )


async def _questions(session: AsyncSession, job: JobRow) -> Sequence[QuestionRow]:
    """Those that somebody has answered for all runs of the same work are there from the start."""
    query = select(QuestionRow).where(QuestionRow.job_id == job.id).order_by(QuestionRow.number)
    return (await session.scalars(query)).all()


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


async def _ask(hold: Hold, job: JobRow, request: str, kept: Sequence[Choice]) -> Triage:
    kit = hold.kit
    zone = (await kit.preferences.get()).timezone
    values = {
        "today": wording.moment(kit.clock.now(), zone),
        "request": request,
        "files": await _files(hold),
        "limits": wording.limits(await kit.policy.effective(job.id), zone),
        "preferences": "\n".join(f"{n}. {each.line}" for n, each in enumerate(kept, start=1)),
    }

    await hold.model(job.model)  # one that is gone or switched off is a matter for a person
    prompt = kit.prompts.render("triage", model=job.model, **values)
    call = ModelCall(
        model_ref=job.model,
        system=prompt.text,
        messages=prompt.messages(),
        prompts=(prompt,),
        purpose=SpendPurpose.TRIAGE,
        job_id=job.id,
    )
    try:
        return await kit.models.structured(call, Triage)
    except InvalidAnswer as error:
        log.warning("Triage of %s gave no usable answer: %s", job.id, error.message)
        return Triage(
            mode=JobMode.SUBSTANTIAL,
            title=job.title,
            deliverables=[WantedDeliverable(kind=DeliverableKind.ANSWER, title=job.title)],
            clauses=[whole(request)],
        )


async def _files(hold: Hold) -> str:
    async with hold.kit.database.session() as session:
        return "\n".join(map(file_line, await items_of(session, hold.job_id)))


def _named(found: Triage, kept: Sequence[Choice]) -> list[Choice]:
    """Numbers that do not exist are ignored."""
    return [kept[n - 1] for n in dict.fromkeys(found.kept) if 0 < n <= len(kept)]


async def _store(
    hold: Hold, session: AsyncSession, job: JobRow, said: Said, read: _Reading
) -> None:
    """All of it or nothing, so that a triage that is repeated after a crash leaves no traces."""
    events, now = hold.kit.events, hold.kit.clock.now()
    found = read.found
    items = await items_of(session, job.id)
    await _settle_uses(hold, session, found, items, said.text)
    job.mode = JobMode.SUBSTANTIAL if is_work(found, read.limits, items) else JobMode.DIRECT
    job.to_choose = found.chooses and job.mode == JobMode.SUBSTANTIAL
    job.updated_at = now
    # Every run of standing work keeps the name that its person gave it.
    if found.title and found.title != job.title and job.standing_id is None:
        job.title = found.title
        await events.append(session, job.id, "job.title", {"title": job.title})
    await _promise(hold, session, job, found, items)
    lines = await Lines.of(session, job, said)
    known = await _questions(session, job)
    points = open_points(found, known)
    has_brief = job.mode == JobMode.SUBSTANTIAL
    # Whatever the model named: what is kept for one kind of work goes for no other.
    kinds = (
        {each.kind for each in promises(found, items)} if has_brief else {DeliverableKind.ANSWER}
    )
    fitting = [each for each in read.kept if each.fits(kinds)]
    kept = await hold.kit.kept.use(session, job, fitting, has_brief=has_brief)
    if has_brief:
        add_clauses(lines, found, read.limits, kept, points)
    await _add_limits(hold, session, job, said.text, lines.rows, read.limits)
    await add_points(
        hold, session, job, points, lines.rows, first=max((q.number for q in known), default=0) + 1
    )
    if job.mode == JobMode.SUBSTANTIAL:
        version = await session.scalar(
            select(func.max(BriefRow.version)).where(BriefRow.job_id == job.id)
        )
        brief = BriefRow(
            job_id=job.id,
            version=(version or 0) + 1,
            purpose=found.purpose,
            audience=found.audience,
            success=found.success,
            clauses=[Clause.model_validate(each).model_dump(mode="json") for each in lines.rows],
            author="agent",
            note="Read from the request.",
            created_at=now,
        )
        session.add(brief)
        await events.append(session, job.id, "brief.changed", {"version": brief.version})
    await session.execute(
        update(CommandRow)
        .where(CommandRow.id.in_([id_ for id_, _ in said.added]))
        .values(lines_read_at=now)
    )
    await hold.enter(session, job, Phase.BRIEF)


async def _settle_uses(
    hold: Hold, session: AsyncSession, found: Triage, items: Sequence[Item], said: str
) -> None:
    for item, use in suggested_uses(found, items):
        is_said = is_use_said(found, item, use, items, said)
        if use == MaterialUse.FOLLOW and not is_said and item.use != MaterialUse.FACTS:
            continue  # it would take away a use that does something, for one that only asks
        infer_use(item, use, is_said=is_said)
        data = {"letter": item.letter, "fields": ["use"]}
        await hold.kit.events.append(session, hold.job_id, "material.changed", data)


async def _promise(
    hold: Hold, session: AsyncSession, job: JobRow, found: Triage, items: Sequence[Item]
) -> None:
    """The files the result will consist of, without content yet."""
    add = hold.kit.deliverables.add
    if job.mode == JobMode.DIRECT:
        title = found.title or "Answer"
        used = next((each.used for each in found.deliverables), None)
        await add(session, job.id, DeliverableKind.ANSWER, title, _ANSWER_FILE, used=used)
        return
    for each in promises(found, items):
        await add(
            session,
            job.id,
            each.kind,
            each.title,
            each.filename,
            used=each.used,
            base_file_id=each.base.file.id if each.base else None,
            look_file_id=each.look.file.id if each.look else None,
            repairs=each.repairs,
            covers_file_ids=[item.file.id for item in each.covers],
        )


async def _add_limits(
    hold: Hold,
    session: AsyncSession,
    job: JobRow,
    request: str,
    clauses: Sequence[ClauseRow],
    limits: ReadLimits,
) -> None:
    problems = [
        (limit.words, why) for limit, why in limits.refused if said_in(limit.words, request)
    ]
    kept = []
    for limit, field, value in limits.kept:
        clause = line_with(limit.words, clauses)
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
