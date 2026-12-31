"""Saying what the records say. Every sentence of an outcome is written here, by code."""

import re
from collections.abc import Iterable, Sequence
from dataclasses import replace

from dobby.contract import Check, CheckStatus, Gap, JobStatus
from dobby.core.characters import cut
from dobby.store.tables import ActionRow, CheckRow, DeliverableRow

from .plan import PlannedCheck
from .records import JobRecords
from .registry import CheckResult

_WORST_FIRST = (
    CheckStatus.FAILED,
    CheckStatus.COULD_NOT_RUN,
    CheckStatus.STALE,
    CheckStatus.NOT_RUN,
    CheckStatus.RUNNING,
)
_FOUND = frozenset({CheckStatus.FAILED, CheckStatus.COULD_NOT_RUN})
_ADDRESS_AT_END = re.compile(r" (?:to|on) (?P<address>\S+)(?: and \d+ more)?$")
_INNER_QUOTES = str.maketrans("“”„", "‘’‚")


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
        plain="",
        to_do="",
    )


def worst_first(open_checks: Iterable[PlannedCheck]) -> list[PlannedCheck]:
    """Failures before what could not be looked at, requirements before general checks."""
    return sorted(
        open_checks,
        key=lambda each: (_WORST_FIRST.index(each.status), each.subject.clause is None),
    )


def headline(
    status: JobStatus,
    open_checks: Sequence[PlannedCheck],
    matters: Sequence[Gap],
    gaps: Sequence[Gap],
    waived: int,
    said: str = "",
) -> str:
    """Of a complete result what came out, in the words of the agent that did the work: `said`,
    once they were held against it. Of a partial one what is missing, in one sentence. `gaps` are
    the `matters` and then the checks."""
    if status == JobStatus.PARTIAL:
        if instead := _instead(open_checks):
            return instead
        # Work that only has to be looked at again has nothing wrong with it that could be named.
        if matters or (open_checks and open_checks[0].status in _FOUND):
            return _heaviest(gaps)
    if said and status == JobStatus.COMPLETE:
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
            (len(matters), "open matter", "to settle"),
        )
        if number
    ]
    return f"{start}: {', '.join(parts)}" if parts else f"{start}: nothing was delivered"


def _heaviest(gaps: Sequence[Gap]) -> str:
    first, more = gaps[0].text, len(gaps) - 1
    if not more:
        return first
    unended = re.sub(r"\.([”’]*)$", r"\1", first)
    return f"{unended}, and {count(more, 'more thing')} {'is' if more == 1 else 'are'} open."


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


def unreported(records: JobRecords) -> list[str]:
    """What an assistant was asked to look into and never reported on, by who ended it."""
    by = dict[str, list[str]]()
    for each in records.unreported:
        by.setdefault(each.stopped_by, []).append(quoted(each.title))
    return [
        f"{f'{person} stopped the work' if person else 'The work'} on {listed(titles)} "
        f"{'' if person else 'ended '}before there was a report, so that may be missing."
        for person, titles in by.items()
    ]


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
    return f"“{cut(text, most)}”"


def ended(sentence: str) -> str:
    """With a full stop, unless a quotation at the end of it has one already."""
    return sentence if re.search(r"[.!?…][”’\"')]*$", sentence) else f"{sentence}."
