"""What a check left open, said twice: plainly for whoever decides about it, and exactly for *Why*
and for a model."""

import re
from collections.abc import Sequence

from dobby.contract import CheckStatus, Gap

from .gap_words import FINDING, GAP_WORDS, GapWords
from .plainly import plainly, writes_comma
from .plan import PlannedCheck
from .registry import Watch
from .words import listed, quoted

_CHANGED = {
    Watch.FILE: "the file",
    Watch.CLAUSE: "the requirement",
    Watch.CLAIMS: "a claim in it",
    Watch.FACTS: "a shared figure",
    Watch.ACTIONS: "an action",
    Watch.USES: "the use of the material",
    Watch.PROMISES: "what it promises",
    Watch.RULES: "the rules to follow",
}
_BEGINS_A_SENTENCE = re.compile(r"(?:The|It|Its|This|There|That|A|An|No|None|Nothing|Only)\b")
_LINE = 90  # characters of a line of the brief; the page opens the whole of it


def gap(group: Sequence[PlannedCheck]) -> Gap:
    """Checks that one cause left open, as something a person can act on. Mostly it is one."""
    if len(group) > 1:
        return _shared_gap(group)
    [planned] = group
    clause, row = planned.subject.clause, planned.row
    return Gap(
        text=_said(planned),
        to_do=_to_do(planned),
        finding=_finding(planned),
        clause_id=clause.id if clause else None,
        check_id=row.id if row else None,
        resolution=_resolution(planned),
    )


# --- For whoever decides --------------------------------------------------------------------------


def plain_finding(planned: PlannedCheck) -> str:
    """What was found, uncut, for where the line of the brief stands beside it already."""
    row = planned.row
    is_exact = planned.status == CheckStatus.FAILED and _words_of(planned).wrong == FINDING
    if row is None or not (planned.subject.clause or row.plain or is_exact):
        return _said(planned)
    found = row.plain or row.summary
    return plainly(found, comma=_comma(planned), most=len(found) + 1)


def is_it_right(planned: PlannedCheck) -> str:
    """What the check would have shown: "Nobody could check whether …" goes on with it."""
    return _about_it(_words_of(planned).whether, planned)


def _said(planned: PlannedCheck) -> str:
    """One sentence about the result, without the name of the check."""
    row, words = planned.row, _words_of(planned)
    whether = _about_it(words.whether, planned)
    if clause := planned.subject.clause:
        whether = f"{quoted(clause.text, most=_LINE)} is met"
    match planned.status:
        case CheckStatus.FAILED if row:
            return _what_is_wrong(planned, words)
        case CheckStatus.COULD_NOT_RUN if row and row.judged_again:
            return f"Two readings disagree on whether {whether}."
        case CheckStatus.COULD_NOT_RUN if row and row.lacks:
            return _not_tried(row.lacks)
        case CheckStatus.COULD_NOT_RUN if row and row.plain:
            return plainly(row.plain, comma=_comma(planned))
        case CheckStatus.COULD_NOT_RUN:
            return f"Nobody could check whether {whether}."
        case CheckStatus.STALE:
            return f"Nobody has checked since the last change whether {whether}."
    return f"Nobody has checked yet whether {whether}."


def _what_is_wrong(planned: PlannedCheck, words: GapWords) -> str:
    row, clause = planned.row, planned.subject.clause
    finding = plainly((row.plain or row.summary) if row else "", comma=_comma(planned))
    if clause:
        line = f"{quoted(clause.text, most=_LINE)} is not met"
        if not finding:
            return f"{line}."
        if _BEGINS_A_SENTENCE.match(finding):
            finding = finding[0].lower() + finding[1:]
        return f"{line}: {finding}"
    if row and (row.plain or words.wrong == FINDING):
        return finding
    wrong = _about_it(words.wrong, planned)
    return wrong[0].upper() + wrong[1:]


def _to_do(planned: PlannedCheck) -> str:
    row, words = planned.row, _words_of(planned)
    match planned.status:
        case CheckStatus.FAILED if row and row.accepted_in:
            return (
                f"You accepted it in round {row.accepted_in}, as it was then. "
                "Accept it again, or tell Dobby to correct it."
            )
        case CheckStatus.FAILED:
            return (row.to_do if row else "") or words.to_do
        case CheckStatus.COULD_NOT_RUN if row and row.to_do:
            return row.to_do
        case CheckStatus.COULD_NOT_RUN if row and row.lacks:
            return _run_it_yourself(row.lacks, has_command=bool(row.shows))
        case CheckStatus.COULD_NOT_RUN if row and (row.resolution or row.judged_again):
            return "Look at it yourself, and accept it if it is right."
        case CheckStatus.COULD_NOT_RUN | CheckStatus.STALE:  # it may well work the next time
            return "Check it again."
    return "Make the checks."


def _words_of(planned: PlannedCheck) -> GapWords:
    return GAP_WORDS[planned.checker.key]


def _comma(planned: PlannedCheck) -> bool:
    return writes_comma(planned.subject.records)


def _about_it(sentence: str, planned: PlannedCheck) -> str:
    """With the title of the file, where there are several."""
    deliverable = planned.subject.deliverable
    alone = deliverable is None or len(planned.subject.records.deliverables) == 1
    it = "the result" if alone or deliverable is None else quoted(deliverable.title, most=60)
    return sentence.replace("{it}", it)


def _not_tried(lacks: Sequence[str]) -> str:
    verb = "is" if len(lacks) == 1 else "are"
    return f"{listed(lacks, most=3)} {verb} not installed here, so nobody has seen it work."


def _run_it_yourself(lacks: Sequence[str], *, has_command: bool) -> str:
    how = ", with the command under Why" if has_command else ""
    return f"Run it where {listed(lacks, most=3)} can be used{how}, and accept it if it works."


# --- Exactly --------------------------------------------------------------------------------------


def _finding(planned: PlannedCheck) -> str:
    row = planned.row
    clause, deliverable = planned.subject.clause, planned.subject.deliverable
    about = f"“{planned.checker.name}”"
    if clause:
        about = f"Requirement {clause.number}, “{clause.text}”"
    if deliverable is not None:
        about = f"{about} in {deliverable.title}"
    summary = row.summary if row else ""
    match planned.status:
        case CheckStatus.FAILED if row and row.accepted_in:
            before = f" It said then: {row.accepted_finding}" if row.accepted_finding else ""
            text = (
                f"{about}: this was accepted in round {row.accepted_in}.{before} "
                f"It now says: {summary}"
            )
        case CheckStatus.FAILED if clause:
            text = f"{about}, is not met. {summary}"
        case CheckStatus.FAILED:  # the name alone says that all is well
            text = f"{about} did not pass. {summary}"
        case CheckStatus.COULD_NOT_RUN:
            text = f"{about} could not be checked, so it may not hold. {summary}"
        case CheckStatus.STALE:
            changed = _what_changed(planned)
            text = f"{about} was checked before {changed} changed, so that no longer counts."
        case _:
            text = f"{about} has not been checked."
    return text.strip()


def _shared_gap(group: Sequence[PlannedCheck]) -> Gap:
    """Only for want of a package, so none of them says anything against the work."""
    first = group[0]
    rows = [each.row for each in group if each.row]
    lacks = list({name.casefold(): name for row in rows for name in row.lacks}.values())
    missing, deliverable = listed(lacks, most=3), first.subject.deliverable
    about = f" of {deliverable.title}" if deliverable else ""
    verb = "is" if len(lacks) == 1 else "are"
    return Gap(
        text=_not_tried(lacks),
        to_do=_run_it_yourself(lacks, has_command=bool(rows[0].shows)),
        finding=f"{missing} {verb} not here, so {len(group)} checks{about} could not be made: "
        f"{listed(quoted(each.name) for each in group)}.",
        check_id=rows[0].id,
        also=[row.id for row in rows[1:]],
        # The one that says more names the command, which settles the others too.
        resolution=rows[0].resolution
        if rows[0].shows
        else f"they have been made where {missing} {verb} installed",
    )


def _resolution(planned: PlannedCheck) -> str:
    row = planned.row
    if planned.status == CheckStatus.FAILED and row and row.accepted_in:
        return "you accept it again"
    if planned.status in {CheckStatus.FAILED, CheckStatus.COULD_NOT_RUN} and row and row.resolution:
        return row.resolution
    if planned.status == CheckStatus.FAILED:
        return planned.checker.closes_when
    return f"the check has run and {planned.checker.closes_when}"


def _what_changed(planned: PlannedCheck) -> str:
    named = [words for watch, words in _CHANGED.items() if watch in planned.checker.watches]
    return " or ".join(named) or "the work"
