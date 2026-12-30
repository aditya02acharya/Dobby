"""What a person must be told with a result, whether or not it is complete."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_UP, Decimal

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.actions.records import BY_LIMITS
from dobby.contract import ActionStatus, CheckStatus, Guess, StrandRole, Verb
from dobby.jobs.guesses import told
from dobby.store.tables import (
    ActionRow,
    EvidenceRow,
    JobRow,
    OutcomeRow,
    StrandRow,
    ToolCallRow,
    ToolCallState,
)

from .plan import PlannedCheck
from .records import JobRecords
from .words import count, effect, ended, listed, quoted

_SEARCH, _OPEN = "search_web", "open_page"
_LOOKING = (_SEARCH, _OPEN)
_HAND_IN = "submit"
_MOST_NAMED = 3
_LONGEST_NAMED = 80
_LONGEST_REPORT = 600


@dataclass(frozen=True)
class Looked:
    """What the job could not look at, and what the agent itself said about its result.

    "Nothing was found" means less when some of the first three are set.
    """

    left_out: int = 0  # search results published after the as-of date
    failed_searches: tuple[str, ...] = ()  # queries that never got an answer
    unopened: tuple[str, ...] = ()  # addresses that never opened
    report: str = ""  # with which the work was handed in: open points, or doubts about a check


async def looked(session: AsyncSession, job_id: str) -> Looked:
    """From the record of what the tools did. A search or a page that worked at a later attempt
    is not counted."""
    calls = await session.execute(
        select(ToolCallRow.tool, ToolCallRow.state, ToolCallRow.arguments, ToolCallRow.data)
        .where(ToolCallRow.job_id == job_id, ToolCallRow.tool.in_(_LOOKING))
        .order_by(ToolCallRow.step, ToolCallRow.id)
    )
    left_out, failed, unopened = 0, dict[str, None](), dict[str, None]()
    for tool, state, arguments, data in calls:
        dropped = str(data.get("dropped", ""))
        left_out += int(dropped) if dropped.isdecimal() else 0
        wanted = str(arguments.get("query" if tool == _SEARCH else "url", "")).strip()
        missed = failed if tool == _SEARCH else unopened
        if state == ToolCallState.FAILED and wanted:
            missed[wanted] = None
        elif state == ToolCallState.DONE:
            missed.pop(wanted, None)
    return Looked(left_out, tuple(failed), tuple(unopened), await _last_report(session, job_id))


async def _last_report(session: AsyncSession, job_id: str) -> str:
    """What the lead said at hand-in, in this round. An agent that hands in again after a repair
    often says nothing more, which does not settle the open points it named before."""
    text = ToolCallRow.data["report"].as_string()
    in_an_earlier_round = exists().where(
        JobRow.id == job_id,
        OutcomeRow.job_id == job_id,
        OutcomeRow.round < JobRow.round,
        OutcomeRow.decided_at >= ToolCallRow.finished_at,
    )
    report = await session.scalar(
        select(text)
        .join(StrandRow, StrandRow.id == ToolCallRow.strand_id)
        .where(
            ToolCallRow.job_id == job_id,
            ToolCallRow.tool == _HAND_IN,
            ToolCallRow.state == ToolCallState.DONE,
            StrandRow.role == StrandRole.LEAD,
            func.btrim(text) != "",
            ~in_an_earlier_round,
        )
        .order_by(ToolCallRow.step.desc(), ToolCallRow.id.desc())
        .limit(1)
    )
    return (report or "").strip()


def disclosures(
    records: JobRecords, planned: list[PlannedCheck], seen: Looked, guesses: Sequence[Guess]
) -> list[str]:
    return [
        *_waivers(planned),
        *_found(planned),
        *_actions(records),
        *_assumptions(guesses),
        *_reviews(records, planned),
        *_costs(records),
        *_left_out(records, seen.left_out),
        *_not_looked_at(seen),
        *_reported(seen.report),
    ]


def _waivers(planned: list[PlannedCheck]) -> list[str]:
    return [
        f"{each.row.waived_by} accepted this gap: {each.name.lower()} "
        f"({each.row.waived_reason}). {each.row.summary}".strip()
        for each in planned
        if each.row and each.status == CheckStatus.WAIVED
    ]


def _found(planned: list[PlannedCheck]) -> list[str]:
    found = []
    for each in planned:
        if (
            each.checker.disclosed
            and each.row
            and each.row.proofs
            and each.status == CheckStatus.PASSED
        ):
            about = each.subject.deliverable
            found.append(f"{about.title}: {each.row.summary}" if about else each.row.summary)
    return found


def _actions(records: JobRecords) -> list[str]:
    said = [
        f"{ended(f'This was proposed and not done: {effect(action)}')} {action.receipt}".strip()
        for action in records.abandoned_actions
        if not records.cut_short(action)  # which is a gap
    ]
    said += dict.fromkeys(  # the same one can have been proposed and refused again
        _refused(action) for action in records.refused_actions
    )
    for action in records.actions:
        where = effect(action)
        match action.status:
            case ActionStatus.CONFIRMED if not action.reversible:
                said.append(ended(f"This was done and cannot be undone: {where}"))
            case ActionStatus.UNKNOWN:
                unknown = ended(f"This may or may not have happened: {where}")
                said.append(f"{unknown} It was not repeated.")
            case ActionStatus.EXECUTING:
                said.append(ended(f"This was still under way: {where}"))
            case ActionStatus.FAILED:
                said.append(ended(f"This was attempted and did not happen: {where}"))
            case _:
                pass
    return said


def _refused(action: ActionRow) -> str:
    by = action.decided_by
    who = "The limits of this job" if not by or by == BY_LIMITS else by
    result = "Nothing was sent." if action.verb == Verb.SHARE else "It was not done."
    return f"{ended(f'{who} refused: {effect(action)}')} {result}"


def _assumptions(guesses: Sequence[Guess]) -> list[str]:
    sentences, more = told(guesses)
    return [*sentences, *([f"Dobby assumed {count(more, 'other thing')} besides."] if more else [])]


def _reviews(records: JobRecords, planned: list[PlannedCheck]) -> list[str]:
    own = {
        each.checker.key
        for each in planned
        if each.row and each.row.same_model_review and each.status == CheckStatus.PASSED
    }
    if not own and not any(row.same_model_review for row in _judged(records)):
        return []
    return [
        "The reviews were made by the same model that did the work, so it may share its own "
        "mistakes. Choose another review model for an independent opinion."
    ]


def _judged(records: JobRecords) -> list[EvidenceRow]:
    return records.evidence_of(records.claims)


def _costs(records: JobRecords) -> list[str]:
    said = []
    spending = records.spending
    if spending.unsettled_calls:
        cents = spending.unsettled_usd.quantize(Decimal("0.01"), rounding=ROUND_UP)
        said.append(
            f"The final cost of {count(spending.unsettled_calls, 'call')} is not known yet. "
            f"It is at most ${cents}."
        )
    if spending.calls_without_cost:
        said.append(
            f"Nobody reported what {count(spending.calls_without_cost, 'call')} cost, so the "
            "amount spent is a lower bound."
        )
    return said


def _left_out(records: JobRecords, dropped: int) -> list[str]:
    if not dropped or records.limits.as_of is None:
        return []
    return [
        f"{count(dropped, 'search result')} published after {records.limits.as_of:%-d %B %Y} "
        "were left out."
    ]


def _not_looked_at(seen: Looked) -> list[str]:
    """A search that failed is not a search that found nothing, and the reader must know which."""
    said = []
    if seen.failed_searches:
        said.append(
            f"Not every search could be made: {len(seen.failed_searches)} failed "
            f"({_some(seen.failed_searches)}). Where this result says that nothing was found, it "
            "may only mean that nobody could look."
        )
    if seen.unopened:
        said.append(
            f"Not every page could be opened: {len(seen.unopened)} stayed closed "
            f"({_some(seen.unopened)}). Nothing on them was read."
        )
    return said


def _reported(report: str) -> list[str]:
    """In the agent's own words and named as such, because nothing here has checked them."""
    if not report:
        return []
    return [f"The agent said when it handed the work in: {quoted(report, most=_LONGEST_REPORT)}"]


def _some(items: tuple[str, ...]) -> str:
    return listed([quoted(each, most=_LONGEST_NAMED) for each in items], most=_MOST_NAMED)
