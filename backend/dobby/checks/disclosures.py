"""What a person must be told with a result, whether or not it is complete."""

from dataclasses import dataclass
from decimal import ROUND_UP, Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import ActionStatus, CheckStatus
from dobby.store.tables import EvidenceRow, ToolCallRow, ToolCallState

from .plan import PlannedCheck
from .records import JobRecords
from .words import count, effect, listed, quoted

_SEARCH, _OPEN = "search_web", "open_page"
_LOOKING = (_SEARCH, _OPEN)
_MOST_NAMED = 3
_LONGEST_NAMED = 80


@dataclass(frozen=True)
class Looked:
    """What the job could not look at. "Nothing was found" means less when some of this is set."""

    left_out: int = 0  # search results published after the as-of date
    failed_searches: tuple[str, ...] = ()  # queries that never got an answer
    unopened: tuple[str, ...] = ()  # addresses that never opened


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
    return Looked(left_out, tuple(failed), tuple(unopened))


def disclosures(records: JobRecords, planned: list[PlannedCheck], seen: Looked) -> list[str]:
    return [
        *_waivers(planned),
        *_found(planned),
        *_actions(records),
        *_assumptions(records),
        *_reviews(records, planned),
        *_costs(records),
        *_left_out(records, seen.left_out),
        *_not_looked_at(seen),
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
        f"This was proposed and not done: {effect(action)}. {action.receipt}".strip()
        for action in records.abandoned_actions
        if not records.cut_short(action)  # which is a gap
    ]
    for action in records.actions:
        where = effect(action)
        match action.status:
            case ActionStatus.CONFIRMED if not action.reversible:
                said.append(f"This was done and cannot be undone: {where}.")
            case ActionStatus.UNKNOWN:
                said.append(f"This may or may not have happened: {where}. It was not repeated.")
            case ActionStatus.EXECUTING:
                said.append(f"This was still under way: {where}.")
            case ActionStatus.FAILED:
                said.append(f"This was attempted and did not happen: {where}.")
            case _:
                pass
    return said


def _assumptions(records: JobRecords) -> list[str]:
    return [
        f"Nobody answered {quoted(question.text)}, so Dobby assumed: {question.assumption}"
        for question in records.questions
        if question.answer is None and question.assumption
    ]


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


def _some(items: tuple[str, ...]) -> str:
    return listed([quoted(each, most=_LONGEST_NAMED) for each in items], most=_MOST_NAMED)
