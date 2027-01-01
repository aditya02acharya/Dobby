"""Saying what the records say. Every sentence of an outcome is written here, by code."""

import re
from collections.abc import Iterable, Sequence
from dataclasses import replace

from dobby.contract import Check, CheckStatus, JobStatus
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
_ADDRESS_AT_END = re.compile(
    r" (?:to|on) (?P<address>\S+)(?: and \d+ more)?(?P<again>, once more)?$"
)
_ONE_FOUND = "Two readings came to different answers. One found a fault: "
_THE_OTHER = " The other found none: "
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
        summary=f"{_ONE_FOUND}{ended(first.summary)}{_THE_OTHER}{ended(second.summary)}",
        proofs=[*first.proofs, *second.proofs],
        resolution="somebody has looked at it and accepts it, or it is changed",
        shows="",
        plain="",
        to_do="",
    )


def readings_of(summary: str) -> tuple[str, str]:
    """What each of the two said."""
    first, _, second = summary.removeprefix(_ONE_FOUND).partition(_THE_OTHER)
    return first, second


def worst_first(open_checks: Iterable[PlannedCheck]) -> list[PlannedCheck]:
    """Failures before what could not be looked at, requirements before general checks."""
    return sorted(
        open_checks,
        key=lambda each: (_WORST_FIRST.index(each.status), each.subject.clause is None),
    )


def headline(records: JobRecords, status: JobStatus, accepted: int, said: str) -> str:
    """For lists, mails and exports: what came out, in the words of the agent that did the work, if
    they were held against it (`said`). Else what there is. What is open is not said here."""
    if status == JobStatus.CANCELLED:
        return "Stopped before it was finished"
    if status == JobStatus.BLOCKED:
        return "There is no result."
    if said:
        return said
    if status == JobStatus.PARTIAL:
        # A check made only in part says what came of it: "Cause found, repair not run."
        partly = [e.shows for e in records.checks if e.status == CheckStatus.COULD_NOT_RUN]
        titles = [each.title for each in records.deliverables]
        return next(filter(None, (*partly, *titles)), records.job.title)
    return (
        f"Complete, with {count(accepted, 'gap')} accepted by a person" if accepted else "Complete"
    )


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
        title = title[: found.start()] + (found["again"] or "")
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
