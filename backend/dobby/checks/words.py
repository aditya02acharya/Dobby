"""Saying what the records say. Every sentence of an outcome is written here, by code."""

import re
from collections.abc import Iterable, Sequence
from dataclasses import replace

from dobby.contract import Check, CheckStatus, Gap, JobStatus
from dobby.store.tables import ActionRow, CheckRow, DeliverableRow

from .plan import PlannedCheck
from .records import JobRecords
from .registry import CheckResult, Watch

_WORST_FIRST = (
    CheckStatus.FAILED,
    CheckStatus.COULD_NOT_RUN,
    CheckStatus.STALE,
    CheckStatus.NOT_RUN,
    CheckStatus.RUNNING,
)
_ADDRESS_AT_END = re.compile(r" (?:to|on) (?P<address>\S+)(?: and \d+ more)?$")
_INNER_QUOTES = str.maketrans("“”„", "‘’‚")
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


def shown(planned: PlannedCheck, row: CheckRow) -> Check:
    """The contract model, with the status the result deserves now."""
    changes: dict[str, object] = {"status": planned.status}
    if planned.status != CheckStatus.FAILED:  # until it fails again, the acceptance is no matter
        changes |= {"accepted_in": None, "accepted_finding": ""}
    return Check.model_validate(row).model_copy(update=changes)


def two_readings(first: Check, second: CheckResult) -> CheckResult:
    """The same work, judged twice with different verdicts. Neither of them can be relied on."""
    return replace(
        second,
        status=CheckStatus.COULD_NOT_RUN,
        summary="Two readings came to different answers. One found a fault: "
        f"{ended(first.summary)} The other found none: {ended(second.summary)}",
        proofs=[*first.proofs, *second.proofs],
        resolution="somebody has looked at it and accepts it, or it is changed",
        shows="",
    )


def gap(group: Sequence[PlannedCheck]) -> Gap:
    """Checks that one cause left open, as something a reader can act on. Mostly it is one."""
    if len(group) > 1:
        return _shared_gap(group)
    [planned] = group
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
    return Gap(
        text=text.strip(),
        clause_id=clause.id if clause else None,
        check_id=row.id if row else None,
        resolution=_resolution(planned),
    )


def _shared_gap(group: Sequence[PlannedCheck]) -> Gap:
    """Only for want of a package, so none of them says anything against the work."""
    first = group[0]
    rows = [each.row for each in group if each.row]
    lacks = list({name.casefold(): name for row in rows for name in row.lacks}.values())
    missing, deliverable = listed(lacks, most=3), first.subject.deliverable
    about = f" of {deliverable.title}" if deliverable else ""
    verb = "is" if len(lacks) == 1 else "are"
    return Gap(
        text=f"{missing} {verb} not here, so {len(group)} checks{about} could not be made: "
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


def worst_first(open_checks: Iterable[PlannedCheck]) -> list[PlannedCheck]:
    """Failures before what could not be looked at, requirements before general checks."""
    return sorted(
        open_checks,
        key=lambda each: (_WORST_FIRST.index(each.status), each.subject.clause is None),
    )


def headline(
    status: JobStatus,
    open_checks: Sequence[PlannedCheck],
    other_gaps: int,
    waived: int,
    said: str = "",
) -> str:
    """What came out, in the words of the agent that did the work: `said`, once they were held
    against it. Otherwise how the job ended."""
    if status == JobStatus.PARTIAL and (instead := _instead(open_checks)):
        return instead
    if said and status in (JobStatus.COMPLETE, JobStatus.PARTIAL):
        return said
    match status:
        case JobStatus.COMPLETE if waived:
            return f"Complete, with {count(waived, 'gap')} accepted by a person"
        case JobStatus.COMPLETE:
            return "Complete"
        case JobStatus.CANCELLED:
            return "Stopped before it was finished"
        case JobStatus.BLOCKED:
            start = "Blocked"
        case _:
            start = "Partial"
    requirements = _requirements(open_checks)
    parts = [
        f"{count(number, noun)} {rest}"
        for number, noun, rest in (
            (requirements, "requirement", "not met"),
            (_failed(open_checks), "other check" if requirements else "check", "failed"),
            (_unlooked(open_checks), "check", "not made"),
            (other_gaps, "open matter", "to settle"),
        )
        if number
    ]
    return f"{start}: {', '.join(parts)}" if parts else f"{start}: nothing was delivered"


def _instead(checks: Sequence[PlannedCheck]) -> str:
    """What a check says in place of the proof it could not give, such as "Cause found, repair not
    run". It counts more than what the agent says of its work, and less than a fault."""
    if any(each.status == CheckStatus.FAILED for each in checks):
        return ""
    said = (
        each.row.shows
        for each in checks
        if each.row and each.status == CheckStatus.COULD_NOT_RUN and each.row.shows
    )
    return next(said, "")


def _requirements(checks: Sequence[PlannedCheck]) -> int:
    return sum(c.status == CheckStatus.FAILED and c.subject.clause is not None for c in checks)


def _failed(checks: Sequence[PlannedCheck]) -> int:
    return sum(c.status == CheckStatus.FAILED and c.subject.clause is None for c in checks)


def _unlooked(checks: Sequence[PlannedCheck]) -> int:
    return sum(c.status != CheckStatus.FAILED for c in checks)


def summary(records: JobRecords, planned: Sequence[PlannedCheck], shown: Sequence[str] = ()) -> str:
    """How many checks passed says little, so it is left out where there is something `shown`."""
    written = [each for each in records.deliverables if records.version(each)]
    sentences = []
    if written:
        sentences.append(f"Delivered: {listed(_file(records, each) for each in written)}.")
    else:
        sentences.append("No file was delivered.")
    if planned and not shown:
        passed = sum(each.status == CheckStatus.PASSED for each in planned)
        sentences.append(f"{passed} of {count(len(planned), 'check')} passed.")
    return " ".join(sentences)


def _file(records: JobRecords, deliverable: DeliverableRow) -> str:
    version = records.version(deliverable)
    return f"{deliverable.filename} (version {version.number})" if version else ""


def effect(action: ActionRow) -> str:
    """What it is and where to. Many titles end with the address, which is not said twice."""
    if not action.destination:
        return action.title
    title, found = action.title, _ADDRESS_AT_END.search(action.title)
    if found and found["address"] in re.split(r"[,;:/\s]+", action.destination):
        title = title[: found.start()]
    return f"{quoted(title)} to {action.destination}"


def count(number: int, noun: str, plural: str = "") -> str:
    return f"{number} {noun if number == 1 else plural or noun + 's'}"


def every(number: int, noun: str, *, one: str, many: str) -> str:
    """ "All 3 claims are supported", and "The one claim is supported"."""
    return f"The one {noun} {one}" if number == 1 else f"All {number} {noun}s {many}"


def listed(items: Iterable[str], *, most: int = 5) -> str:
    """ "a, b and c", and how many more there are."""
    names = [item for item in items if item]
    if len(names) > most:
        names = [*names[:most], f"{len(names) - most} more"]
    if len(names) < 2:
        return "".join(names)
    return f"{', '.join(names[:-1])} and {names[-1]}"


def quoted(text: str, *, most: int = 160) -> str:
    """In quotation marks, with single ones for a quotation inside it."""
    text = re.sub(r'"([^"]*)"', r"‘\1’", " ".join(text.split())).translate(_INNER_QUOTES)
    return f"“{text if len(text) <= most else text[: most - 1].rstrip() + '…'}”"


def ended(sentence: str) -> str:
    """With a full stop, unless a quotation at the end of it has one already."""
    return sentence if re.search(r"[.!?…][”’\"')]*$", sentence) else f"{sentence}."
