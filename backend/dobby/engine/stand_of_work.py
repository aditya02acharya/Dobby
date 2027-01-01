"""Where the work stands, in the lines of an opening. Pure functions over records.

None of it binds, and `recall` has all of it. So where there is little room the newest lines stay.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import cached_property

from dobby.actions.figures import OPENS_A_PAGE
from dobby.contract import ActionStatus, Check, CheckStatus, Deliverable, Guess, StrandRole
from dobby.core.characters import cut
from dobby.core.tokens import shorten, text_tokens
from dobby.jobs.instructions import lines_of
from dobby.store.tables import (
    ActionRow,
    ClaimRow,
    ConflictRow,
    FactRow,
    NoteKind,
    NoteRow,
    RoundRow,
    StrandRow,
)
from dobby.tools.base import in_one_line
from dobby.tools.lists import claim_line, conflict_line, fact_line

from . import wording
from .records import StrandRecords
from .view import is_open

_LONGEST_FINDING = 1_000  # characters
_POINTER = 16  # tokens
_LONGEST_DONE = 2_000  # tokens
_DONE_SHARE = 0.1  # of the room
_FOUND = {NoteKind.FOUND: "Found", NoteKind.FAILED: "Did not work"}
_AHEAD = {NoteKind.OPEN: "Open", NoteKind.NEXT: "Next"}


@dataclass(frozen=True)
class Known:
    """One part of what the job knows by now."""

    section: str  # of the prompt `opening`
    lines: Sequence[str]
    reopen: str  # what to pass to `recall`
    from_start: bool = False  # the first of them matter most

    @cached_property
    def tokens(self) -> int:
        return sum(text_tokens(line) + 1 for line in self.lines)


def what_stands(
    records: StrandRecords, deliverables: Sequence[Deliverable], checks: Sequence[Check]
) -> list[Known]:
    """`checks` as they stand now, each stale one with what it was."""
    files = {each.id: each for each in deliverables}
    is_lead = records.strand.role == StrandRole.LEAD
    loose = [
        each
        for each in records.claims
        if not each.deliverable_ids and (is_lead or each.strand_id == records.strand.id)
    ]
    material = wording.material(records.material, records.read, records.looks)
    return [
        Known("material", material.splitlines(), "files", from_start=True),
        Known("gaps", gaps(checks, files), "checks"),
        Known("accepted", accepted(checks, files), "checks"),
        Known("assistants", assistants(records.assistants if is_lead else []), "reports"),
        Known("guesses", guesses(records.guesses), "claims"),
        Known("claims", claims(loose), "claims"),
        Known("facts", facts(records.facts), "facts"),
        Known("conflicts", conflicts(records.conflicts), "conflicts"),
        Known("decisions", wording.decisions(records.decisions), "decisions"),
        Known("actions", wording.actions(not_done(records.actions)), "actions"),
        Known("sources", wording.sources(records.sources), "sources"),
        Known("notes", own_notes(records.notes), "notes"),
        Known("rounds", rounds(records.rounds, records), "rounds"),
        Known("findings", findings(records.notes, records.job.round), "notes"),
    ]


def fitted(known: Known, tokens: int) -> str:
    """The newest lines that fit, and how to read the others."""
    if known.from_start:
        rest = f"\n[Shortened. Call recall with id {known.reopen} for the rest.]"
        text = shorten("\n".join(known.lines), tokens, rest)
        return f"{text}\n</outside>" if is_open(text) else text
    kept: list[str] = []
    hidden = len(known.lines)
    left = tokens - (_POINTER if known.tokens > tokens else 0)
    for line in reversed(known.lines):
        left -= text_tokens(line) + 1
        if left < 0:
            break
        kept.append(line)
        hidden -= 1
    if hidden:
        what = "more" if not kept else "earlier"
        kept.append(f"- [{hidden} {what}: recall {known.reopen}]")
    return "\n".join(reversed(kept))


def gaps(checks: Iterable[Check], files: Mapping[str, Deliverable]) -> list[str]:
    """What the checks found, as it was said then. Of work that has changed since nobody knows
    whether it still holds, and the line says so."""
    # What is true of the work now goes last, because `fitted` drops the first lines.
    ordered = sorted(checks, key=lambda check: check.status == CheckStatus.FAILED)
    return [
        f"- {check.name}{_in(files, check)}{_overtaken(files, check)}: {_finding(check)}"
        for check in ordered
        if check.status == CheckStatus.FAILED or _was(check, CheckStatus.FAILED)
    ]


def _was(check: Check, status: CheckStatus) -> bool:
    return check.status == CheckStatus.STALE and check.was == status


def _overtaken(files: Mapping[str, Deliverable], check: Check) -> str:
    if check.status != CheckStatus.STALE:
        return ""
    file = files.get(check.deliverable_id or "")
    if file and check.version and check.version != file.current_version:
        return f", of version {check.version}; version {file.current_version} is not checked yet"
    return ", before the last change; not checked again yet"


def _finding(check: Check) -> str:
    return cut(" ".join(check.summary.split()), _LONGEST_FINDING)


def accepted(checks: Iterable[Check], files: Mapping[str, Deliverable]) -> list[str]:
    return [
        f"- {check.name}{_in(files, check)}, accepted by {check.waived_by}"
        for check in checks
        if check.status == CheckStatus.WAIVED or _was(check, CheckStatus.WAIVED)
    ]


def _in(files: Mapping[str, Deliverable], check: Check) -> str:
    file = files.get(check.deliverable_id or "")
    return f" in {file.filename}" if file else ""


def assistants(rows: Iterable[StrandRow]) -> list[str]:
    """Always named after a cut, so that nobody is engaged twice."""
    lines = []
    for row in rows:
        title = in_one_line(row.title)
        if row.finished_at is None:
            lines.append(f"- {title}: at work")
        elif row.given_at_step is None:
            lines.append(f"- {title}: has reported, and you get the report next")
        else:
            lines.append(f"- {title}: has reported; recall {row.id} opens the report")
    return lines


def done_outside(rows: Iterable[ActionRow], zone: str, room: int) -> str:
    """What has happened and cannot be taken back, the newest last. It binds, so it is short
    enough to leave a small model room to work. The ledger knows of the others too."""
    done = sorted(filter(_has_happened, rows), key=lambda row: row.finished_at or row.proposed_at)
    lines = [
        f"- {wording.moment(row.finished_at or row.proposed_at, zone)}: {in_one_line(row.title)}"
        f"{'' if row.destination in row.title else f' ({in_one_line(row.destination)})'}"
        for row in done
    ]
    most = min(_LONGEST_DONE, int(room * _DONE_SHARE))
    return fitted(Known("done", lines, "actions"), most)


def not_done(rows: Iterable[ActionRow]) -> list[ActionRow]:
    return [row for row in rows if not _has_happened(row)]


def _has_happened(row: ActionRow) -> bool:
    """Opening a page only reads, and the page is among the sources."""
    return row.status == ActionStatus.CONFIRMED and row.tool != OPENS_A_PAGE


def claims(rows: Iterable[ClaimRow]) -> list[str]:
    return [claim_line(row) for row in rows]


def facts(rows: Iterable[FactRow]) -> list[str]:
    return [fact_line(row) for row in rows]


def conflicts(rows: Iterable[ConflictRow]) -> list[str]:
    return [conflict_line(row) for row in rows]


def guesses(rows: Iterable[Guess]) -> list[str]:
    """Only by what they are about: their words stand in the lines and open points."""
    refs = ", ".join(row.ref for row in rows)
    return [f"- {refs}"] if refs else []


def rounds(rows: Iterable[RoundRow], records: StrandRecords) -> list[str]:
    """What became of each round that has ended. What was asked stands under its number."""
    lines = []
    for row in rows:
        if row.closed_at is None:
            continue
        said = [each for each in records.commands if each.round == row.number]
        lines_read = sorted({n for each in said for n in lines_of(each, records.clauses)})
        parts = [", ".join(f"i{each.number}" for each in said)]
        parts.append(f"lines {', '.join(map(str, lines_read))}" if lines_read else "")
        stored = sum(row.versions_after.get(k) != v for k, v in row.versions_before.items())
        stored += len(row.versions_after.keys() - row.versions_before.keys())
        parts.append(f"{stored} file{'' if stored == 1 else 's'} changed")
        if outcome := records.outcomes.get(row.number):
            parts.append(f"ended {outcome.status}")
        lines.append(f"- Round {row.number}: {'; '.join(filter(None, parts))}")
    return lines


def own_notes(rows: Iterable[NoteRow]) -> list[str]:
    return [f"- {row.text}" for row in rows if row.kind == NoteKind.RUNNING]


def findings(rows: Sequence[NoteRow], round_number: int) -> list[str]:
    """What the agent wrote down of steps that left its view. What it found holds in later rounds
    too. What was open and next then only counts until it wrote down more."""
    lines = [
        f"- {_FOUND[row.kind]}{_when(row, round_number)}: {row.text}"
        for row in rows
        if row.kind in _FOUND
    ]
    written = [row for row in rows if row.round == round_number and row.kind != NoteKind.RUNNING]
    last = max((row.through_position or 0 for row in written), default=0)
    return lines + [
        f"- {_AHEAD[row.kind]}: {row.text}"
        for row in written
        if row.kind in _AHEAD and row.through_position == last
    ]


def _when(row: NoteRow, round_number: int) -> str:
    return "" if row.round == round_number else f" in round {row.round}"
