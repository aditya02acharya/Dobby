"""Why a check says what it says, and why an action was proposed or happened."""

from collections.abc import Iterator

from dobby.actions.records import BY_LIMITS
from dobby.checks.words import count, ended, listed, quoted
from dobby.contract import ActionStatus, CheckStatus, Why, WhyRest
from dobby.store.tables import ActionRow

from .sheet import Sheet
from .words import capital, judge, result_of

_UNMADE = (CheckStatus.NOT_RUN, CheckStatus.RUNNING)
_ENDS = {
    ActionStatus.PROPOSED: "It waits for a decision, and nothing has happened.",
    ActionStatus.APPROVED: "It has not happened yet.",
    ActionStatus.DENIED: "It did not happen.",
    ActionStatus.VOIDED: "It did not happen.",
    ActionStatus.EXPIRED: "Nobody decided in time, and it did not happen.",
    ActionStatus.EXECUTING: "It is being done now.",
    ActionStatus.FAILED: "It failed.",
    ActionStatus.UNKNOWN: "Whether it happened is not known.",
    ActionStatus.CONFIRMED: "It happened.",
}


async def check(sheet: Sheet, check_id: str) -> Why | None:
    found = next((each for each in sheet.checks if each.id == check_id), None)
    if found is None:
        return None
    ran = await sheet.moment("check.finished", "check_id", check_id, last=True)
    clause = next((each for each in sheet.records.clauses if each.id == found.clause_id), None)
    rests = [WhyRest(text=clause.text, ref=f"l{clause.number}")] if clause else []
    for each in sheet.records.deliverables:
        if each.id == found.deliverable_id:
            version = f", version {found.version}" if found.version else ""
            rests.append(WhyRest(text=f"{quoted(each.title)}{version}"))
    result = await result_of(sheet, found)
    made_before = f" It was made {count(found.attempts, 'time')}." if found.attempts > 1 else ""
    return Why(
        title=clause.text if clause else found.name,
        by=capital(judge(sheet, found)) if found.status not in _UNMADE else "Dobby",
        at=found.ran_at,
        event_seq=ran.seq if ran else None,
        rests_on=rests or [WhyRest(text=found.description or found.name)],
        checked=capital(result) + made_before,
        open_ref=found.deliverable_id or "",
    )


async def action(sheet: Sheet, action_id: str) -> Why | None:
    row = next((each for each in sheet.records.every_action if each.id == action_id), None)
    if row is None:
        return None
    last = await sheet.moment("action.finished", "action_id", action_id, last=True)
    told = last or await sheet.moment("action.proposed", "action_id", action_id)
    decided = row.status not in (ActionStatus.PROPOSED, ActionStatus.EXPIRED) and row.decided_by
    dobby = await sheet.dobby(row.strand_id, told.seq if told else None)
    word = "allowed" if row.decided_by == BY_LIMITS else "approved"
    by = f"{'refused' if row.status == ActionStatus.DENIED else word} by {row.decided_by}"
    return Why(
        title=f"{row.title}: {row.destination}" if row.destination else row.title,
        by=f"{dobby}, {by}" if decided else dobby,
        at=row.finished_at or row.decided_at or row.proposed_at,
        event_seq=told.seq if told else None,
        rests_on=[*_behind(sheet, row)] or [sheet.request()],
        checked=" ".join(_of_action(row, by_person=bool(row.decided_by_id))),
        if_wrong="" if row.reversible else "It cannot be taken back.",
        open_ref=row.id,
    )


def _behind(sheet: Sheet, row: ActionRow) -> Iterator[WhyRest]:
    if row.reason:
        yield WhyRest(text=ended(row.reason))
    if row.guidance:
        yield WhyRest(text=f"{capital(row.decided_by or '')} said: {quoted(row.guidance)}")
    attached = row.payload.get("attachments") or []
    ids = {each.get("deliverable_id") for each in attached if isinstance(each, dict)}
    if titles := listed(
        quoted(each.title) for each in sheet.records.deliverables if each.id in ids
    ):
        yield WhyRest(text=f"What goes with it: {titles}")


def _of_action(row: ActionRow, *, by_person: bool) -> Iterator[str]:
    yield _ENDS[row.status]
    if row.receipt:
        yield f"The answer to it: {quoted(row.receipt)}"
    if by_person and row.status in (ActionStatus.CONFIRMED, ActionStatus.UNKNOWN):
        yield "A program saw to it that exactly what was approved was done."
    yield f"Its fingerprint is {row.fingerprint[:12]}."
