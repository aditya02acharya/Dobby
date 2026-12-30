"""What a person must be told with a result, whether or not it is complete."""

from decimal import ROUND_UP, Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import ActionStatus, CheckStatus
from dobby.store.tables import EvidenceRow, ToolCallRow

from .plan import PlannedCheck
from .records import JobRecords
from .words import count, effect, quoted


async def dropped_results(session: AsyncSession, job_id: str) -> int:
    """How many search results were left out because of the as-of date."""
    dropped = ToolCallRow.data["dropped"].astext
    query = select(dropped).where(ToolCallRow.job_id == job_id, dropped.is_not(None))
    return sum(int(value) for value in await session.scalars(query) if value.isdecimal())


def disclosures(records: JobRecords, planned: list[PlannedCheck], dropped: int) -> list[str]:
    return [
        *_waivers(planned),
        *_found(planned),
        *_actions(records),
        *_assumptions(records),
        *_reviews(records, planned),
        *_costs(records),
        *_left_out(records, dropped),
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
