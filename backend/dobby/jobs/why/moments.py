"""Why something happened. Every type of event has a sentence here."""

from collections.abc import Awaitable, Callable

from sqlalchemy import select

from dobby.checks.words import count, ended, quoted
from dobby.contract import CostBasis, Why, WhyRest
from dobby.store.job_state import NEXT_RUN
from dobby.store.tables import (
    CommandRow,
    ConflictRow,
    DecisionRow,
    EventRow,
    EvidenceRow,
    FactRow,
    OutcomeRow,
    ReproductionRow,
    RoundRow,
    VerdictRow,
)

from .event import Moment
from .sheet import Sheet
from .titles import title_of
from .words import capital

type Explain = Callable[[str], Awaitable[Why | None]]

# A model did these. The rest, as far as no person did it, is the program itself.
_BY_A_MODEL = frozenset(
    {
        "brief.read",
        "claim.added",
        "conflict.found",
        "deliverable.added",
        "deliverable.version",
        "job.title",
        "question.asked",
        "source.added",
        "strand.finished",
        "strand.started",
        "tool.finished",
        "tool.started",
    }
)
# What brought about something that nobody asked for in words.
_CAUSES = {
    "check.planned": "The brief and the files as they were then.",
    "closing.started": "A word to finish, or what was left of the time and the money.",
    "model.degraded": "What the gateway answered.",
    "notice": "What was left of the time and the money.",
}
_BASIS = {
    CostBasis.REPORTED: "The gateway said so.",
    CostBasis.COMPUTED: "A program worked it out from the price list.",
    CostBasis.UNKNOWN: "No. Nobody reported what it cost.",
}


async def moment(sheet: Sheet, seq: int, explain: Explain) -> Why | None:
    event = await sheet.session.get(EventRow, seq)
    if event is None or event.job_id != sheet.job_id:
        return None
    command_id = event.data.get("command_id")
    command = await sheet.session.get(CommandRow, command_id) if command_id else None
    at = Moment(sheet, event, command)
    record = await explain(at.ref) if at.ref else None
    rests = await _rests(at)
    if record and not rests:
        rests = record.rests_on
    return Why(
        title=title_of(at),
        by=await _by(at, record),
        at=event.at,
        event_seq=seq,
        rests_on=rests or [await _what_asked_for_it(at)],
        checked=_checked(at, record),
        if_wrong=record.if_wrong if record else "",
        open_ref=_open(at, record),
    )


async def _by(at: Moment, record: Why | None) -> str:
    sheet, kind = at.sheet, at.event.type
    if at.is_by_a_person:
        return at.who
    if kind == "check.finished" and record:
        return record.by
    if kind == "claim.reviewed":
        passage = await sheet.session.get(EvidenceRow, at.text("evidence_id"))
        if passage and passage.reviewer:
            return capital(sheet.reviewer(passage.reviewer, same=passage.same_model_review))
    if at.text("model"):
        return f"Dobby, with {sheet.model(at.text('model'))}"
    if kind in _BY_A_MODEL or at.event.actor == "agent":
        return await sheet.dobby(at.text("strand_id"), at.event.seq)
    return "Dobby"


async def _what_asked_for_it(at: Moment) -> WhyRest:
    """The person who did it, or else the words with which that round began."""
    if at.is_by_a_person and at.event.type != "job.created":
        return WhyRest(text=f"{at.who} decided it.")
    if at.event.actor == NEXT_RUN:
        return WhyRest(text="The next run of this work was due.")
    if cause := _CAUSES.get(at.event.type):
        return WhyRest(text=cause)
    begun = await at.sheet.session.scalar(
        select(RoundRow)
        .where(RoundRow.job_id == at.sheet.job_id, RoundRow.opened_at <= at.event.at)
        .order_by(RoundRow.number.desc())
        .limit(1)
    )
    if begun and begun.command_id:
        command = await at.sheet.session.get(CommandRow, begun.command_id)
        if command and command.text:
            return WhyRest(text=quoted(command.text, most=400))
    return at.sheet.request()


async def _rests(at: Moment) -> list[WhyRest]:
    """What the record of that moment says itself."""
    session, kind = at.sheet.session, at.event.type
    match kind.partition(".")[0]:
        case "command" | "round" | "strand" if at.command and at.command.text:
            return [WhyRest(text=quoted(at.command.text, most=400))]
        case "strand" if at.strand and at.strand.assignment:
            return [WhyRest(text=quoted(at.strand.assignment, most=400))]
        case "conflict":
            row = await session.get(ConflictRow, at.text("conflict_id"))
            return _positions(at, row) if row else []
        case "decision":
            query = select(DecisionRow.rationale).where(
                DecisionRow.job_id == at.sheet.job_id, DecisionRow.text == at.text("text")
            )
            reason = await session.scalar(query.limit(1))
            return [WhyRest(text=reason)] if reason else []
        case "fact":
            fact = await session.get(FactRow, at.text("fact_id"))
            claims = at.sheet.records.claims
            claim = next((each for each in claims if fact and each.id == fact.claim_id), None)
            return [WhyRest(text=claim.text, ref=f"c{claim.number}")] if claim else []
        case "outcome":
            return await _outcome(at)
        case "verdict":
            note = await session.scalar(
                select(VerdictRow.note).where(VerdictRow.job_id == at.sheet.job_id)
            )
            return [WhyRest(text=quoted(note))] if note else []
        case "reproduced":
            tried = await session.get(ReproductionRow, at.text("reproduction_id"))
            said = ": ".join(filter(None, (tried.exception, tried.message))) if tried else ""
            return [WhyRest(text=said or tried.command)] if tried else []
    return _said(at)


def _said(at: Moment) -> list[WhyRest]:
    source_id = at.text("source_id")
    if at.event.type == "tool.finished" and source_id == "":
        result = at.data.get("result")
        source_id = str(result.get("source_id", "")) if isinstance(result, dict) else ""
    if source := at.sheet.records.source(source_id):
        return [WhyRest(text=source.title, source_id=source.id)]
    if at.event.type == "spend":
        return [WhyRest(text=f"A call to {at.sheet.model(at.text('model'))}.")]
    for key in ("url", "problem", "reason", "obstacle", "note"):
        if (said := at.text(key)) and ended(said) != title_of(at):
            return [WhyRest(text=capital(said))]
    return []


def _positions(at: Moment, row: ConflictRow) -> list[WhyRest]:
    said = [
        WhyRest(text=ended(each["value"]), source_id=each.get("source_id"))
        for each in row.positions
    ]
    if at.data.get("resolved") and row.resolution:
        said.append(WhyRest(text=row.resolution))
    return said or [WhyRest(text=row.summary)]


async def _outcome(at: Moment) -> list[WhyRest]:
    query = (
        select(OutcomeRow)
        .where(OutcomeRow.job_id == at.sheet.job_id, OutcomeRow.decided_at <= at.event.at)
        .order_by(OutcomeRow.decided_at.desc())
        .limit(1)
    )
    row = await at.sheet.session.scalar(query)
    if row is None:
        return []
    gaps = [WhyRest(text=gap["text"], ref=gap.get("check_id") or "") for gap in row.gaps]
    return gaps or ([WhyRest(text=row.summary)] if row.summary else [])


def _checked(at: Moment, record: Why | None) -> str:
    match at.event.type:
        case "spend":
            return _BASIS.get(CostBasis(at.text("basis") or CostBasis.UNKNOWN), "No.")
        case "check.finished" if said := (at.text("summary") or at.text("reason")):
            return ended(said)
        case "outcome":
            return "A program decided it from the checks."
        case "deliverable.version" | "deliverable.added":
            made = [
                each
                for each in at.sheet.checks
                if each.deliverable_id == at.text("deliverable_id")
                and each.version == at.number("version")
            ]
            return f"{count(len(made), 'check')} looked at this version." if made else "No."
    return record.checked if record else "No."


def _open(at: Moment, record: Why | None) -> str:
    named = at.text("deliverable_id")
    if any(each.id == named for each in at.sheet.records.deliverables):
        return named
    if at.sheet.records.source(at.text("source_id")):
        return at.text("source_id")
    return record.open_ref if record else ""
