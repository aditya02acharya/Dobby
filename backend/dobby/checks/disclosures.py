"""What a person must be told with a result, whether or not it is complete."""

import re
from dataclasses import dataclass
from decimal import ROUND_UP, Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.actions.records import BY_LIMITS
from dobby.contract import Act, ActionStatus, Ask, CheckStatus, Limits, Support, Verb
from dobby.core.characters import cut
from dobby.store.tables import (
    ActionRow,
    EvidenceRow,
    JobRow,
    ToolCallRow,
    ToolCallState,
)

from .causes import closed_as_one
from .plan import PlannedCheck
from .records import JobRecords
from .words import count, effect, ended, listed, quoted, unreported

_SEARCH, _OPEN = "search_web", "open_page"
_LOOKING = (_SEARCH, _OPEN)
_MOST_NAMED = 3
_LONGEST_NAMED = 80
_LONGEST_REPORT = 600
_LIMITS = {
    "source_mode": "whether anything but your files may be used",
    "as_of": "the date up to which sources count",
    "freshness_days": "how old a source may be",
    "allowed_domains": "the permitted sites",
    "blocked_domains": "the forbidden sites",
    "permissions": "what may be done outside",
}


@dataclass(frozen=True)
class Told:
    key: str  # "told:<key>", as in `Digest`
    text: str
    weighs: bool = False  # whoever uses the result must not read past it


@dataclass(frozen=True)
class Looked:
    """What the job could not look at.

    "Nothing was found" means less when some of it is set.
    """

    left_out: int = 0  # search results published after the as-of date
    failed_searches: tuple[str, ...] = ()  # queries that never got an answer
    unopened: tuple[str, ...] = ()  # addresses that never opened


async def looked(session: AsyncSession, job: JobRow) -> Looked:
    """From the record of what the tools did. A search or a page that worked at a later attempt
    is not counted."""
    calls = await session.execute(
        select(ToolCallRow.tool, ToolCallRow.state, ToolCallRow.arguments, ToolCallRow.data)
        .where(ToolCallRow.job_id == job.id, ToolCallRow.tool.in_(_LOOKING))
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


def disclosures(records: JobRecords, planned: list[PlannedCheck], seen: Looked) -> list[Told]:
    return [
        *went_back(records),
        *_unchanged(records),
        *_waivers(planned),
        *_settled(records),
        *_found(planned),
        *_actions(records),
        *_costs(records),
        *_left_out(records, seen.left_out),
        *_not_looked_at(records, seen),
        *(
            Told(f"told:unreported:{number}", each, weighs=True)
            for number, each in enumerate(unreported(records), start=1)
        ),
    ]


def went_back(records: JobRecords) -> list[Told]:
    """What going back to an earlier round could not take back, and what is no longer as it was."""
    then = records.went_back_to
    if then is None or then.closed_at is None:
        return []
    said = [
        Told(
            f"told:done:{action.id}",
            ended(f"This was done after round {then.number} and stays done: {effect(action)}"),
            weighs=True,
        )
        for action in records.done_behind
    ]
    before = Limits.model_validate(then.limits)
    changed = [
        words
        for field, words in _LIMITS.items()
        if getattr(before, field) != getattr(records.limits, field)
    ]
    if changed:
        since = f"Changed since round {then.number}, and it holds now: {listed(changed)}."
        said.append(Told("told:limits", since))
    return said


def _unchanged(records: JobRecords) -> list[Told]:
    """Somebody asked for a change, and the same files stand there as complete as before."""
    now = records.round
    if now is None or not now.versions_before or now.from_round:
        return []
    if any(each.proposed_at >= now.opened_at for each in records.every_action):
        return []  # the round was about something else than the files
    if now.versions_before != {each.id: each.current_version for each in records.deliverables}:
        return []
    said = "Nothing in the result was changed in this round."
    return [Told("told:unchanged", said, weighs=True)]


def _waivers(planned: list[PlannedCheck]) -> list[Told]:
    return [
        Told(
            f"told:accepted:{first.id}",
            f"{first.waived_by} accepted this gap: {listed(each.name.lower() for each in group)} "
            f"({first.waived_reason}). {' '.join(dict.fromkeys(row.summary for row in rows))}",
        )
        for group in closed_as_one(each for each in planned if each.status == CheckStatus.WAIVED)
        if (rows := [each.row for each in group if each.row]) and (first := rows[0])
    ]


def _settled(records: JobRecords) -> list[Told]:
    """What somebody closed although no check speaks of it."""
    said = []
    for row in records.ask_answers:
        ask = Ask.model_validate(row.asked)
        if row.round != records.job.round or row.answer is None:
            continue
        chosen = ask.answers[row.answer]
        if chosen.act == Act.SETTLE and not any(each.startswith("check:") for each in ask.covers):
            said.append(
                Told(
                    f"told:decided:{row.id}", f"{row.by} decided: {ask.text} {ended(chosen.label)}"
                )
            )
    return said


def _found(planned: list[PlannedCheck]) -> list[Told]:
    found = []
    for each in planned:
        if (
            each.checker.disclosed
            and each.row
            and each.row.proofs
            and each.status == CheckStatus.PASSED
        ):
            about = each.subject.deliverable
            said = f"{about.title}: {each.row.summary}" if about else each.row.summary
            found.append(Told(f"told:found:{each.row.id}", said))
    return found


def _actions(records: JobRecords) -> list[Told]:
    said = []
    for action in records.abandoned_actions:
        if not records.is_still_open(action):  # which is a gap
            not_done = ended(f"This was proposed and not done: {effect(action)}")
            key, text = f"told:action:{action.id}", f"{not_done} {action.receipt}".strip()
            said.append(Told(key, text, weighs=True))
    refused: dict[str, str] = {}  # the same one can have been proposed and refused again
    for action in records.refused_actions:
        refused.setdefault(_refused(action), action.id)
    said += [Told(f"told:action:{id_}", text, weighs=True) for text, id_ in refused.items()]
    for action in records.actions:
        key, where = f"told:action:{action.id}", effect(action)
        match action.status:
            case ActionStatus.UNKNOWN:
                unknown = ended(f"This may or may not have happened: {where}")
                said.append(Told(key, f"{unknown} It was not repeated.", weighs=True))
            case ActionStatus.EXECUTING:
                under_way = ended(f"This was still under way: {where}")
                said.append(Told(key, under_way, weighs=True))
            case ActionStatus.FAILED:
                failed = ended(f"This was attempted and did not happen: {where}")
                said.append(Told(key, failed, weighs=True))
            case _:
                pass
    return said


def _refused(action: ActionRow) -> str:
    by = action.decided_by
    who = "The limits of this job" if not by or by == BY_LIMITS else by
    result = "Nothing was sent." if action.verb == Verb.SHARE else "It was not done."
    return f"{ended(f'{who} refused: {effect(action)}')} {result}"


def judged_alone(records: JobRecords, planned: list[PlannedCheck]) -> list[str]:
    """Only where nothing else speaks for the result: no source, no program, no other model."""
    done = [each.row for each in planned if each.row and each.status == CheckStatus.PASSED]
    # A review that found nothing to judge has no reviewer, and proves nothing.
    proofs = [each for each in done if each.reviewer or each.shows]
    judged = [row for row in _judged(records) if row.support == Support.SUPPORTED]
    own = [each.same_model_review for each in (*proofs, *judged)]
    if not own or not all(own):
        return []
    return [
        "Only the model that did the work has judged it, so it may share its own mistakes. Choose "
        "another review model for an independent opinion."
    ]


def _judged(records: JobRecords) -> list[EvidenceRow]:
    return records.evidence_of(records.claims)


def _costs(records: JobRecords) -> list[Told]:
    said = []
    spending = records.spending
    if spending.unsettled_calls:
        cents = spending.unsettled_usd.quantize(Decimal("0.01"), rounding=ROUND_UP)
        said.append(
            Told(
                "told:cost",
                f"The final cost of {count(spending.unsettled_calls, 'call')} is not known yet. "
                f"It is at most ${cents}.",
            )
        )
    if spending.calls_without_cost:
        said.append(
            Told(
                "told:unknown_cost",
                f"Nobody reported what {count(spending.calls_without_cost, 'call')} cost, so the "
                "amount spent is a lower bound.",
            )
        )
    return said


def _left_out(records: JobRecords, dropped: int) -> list[Told]:
    if not dropped or records.limits.as_of is None:
        return []
    return [
        Told(
            "told:left_out",
            f"{count(dropped, 'search result')} published after "
            f"{records.limits.as_of:%-d %B %Y} were left out.",
        )
    ]


def _not_looked_at(records: JobRecords, seen: Looked) -> list[Told]:
    """A search that failed is not a search that found nothing, and the reader must know which. It
    weighs when they had named the page themselves."""
    said = []
    if seen.failed_searches:
        searches = (
            f"Not every search could be made: {len(seen.failed_searches)} failed "
            f"({_some(seen.failed_searches)}). Where this result says that nothing was found, it "
            "may only mean that nobody could look."
        )
        said.append(Told("told:searches", searches))
    if seen.unopened:
        pages = (
            f"Not every page could be opened: {len(seen.unopened)} stayed closed "
            f"({_some(seen.unopened)}). Nothing on them was read."
        )
        theirs = _bare(_words_of_theirs(records))
        named = any(_bare(each) in theirs for each in seen.unopened)
        said.append(Told("told:pages", pages, weighs=named))
    return said


def _words_of_theirs(records: JobRecords) -> str:
    """All that people wrote about this job, and what it watches for them."""
    watched = str(records.standing.trigger.get("url", "")) if records.standing else ""
    return "\n".join(
        [
            records.job.request,
            watched,
            *(each.text for each in records.typed),
            *(each.answer or "" for each in records.questions),
            *(each.words for each in records.clauses),
        ]
    )


def _bare(words: str) -> str:
    """Addresses without what people leave out when they write them."""
    return re.sub(r"https?://(?:www\.)?|\bwww\.|/+(?=\s|$)", "", words.casefold())


def handed_in_with(report: str) -> str:
    """In the agent's own words. Nothing here has checked them, so they never stand in a sentence
    of this module."""
    return cut(" ".join(report.split()), _LONGEST_REPORT)


def _some(items: tuple[str, ...]) -> str:
    return listed([quoted(each, most=_LONGEST_NAMED) for each in items], most=_MOST_NAMED)
