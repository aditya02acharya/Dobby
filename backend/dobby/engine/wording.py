"""Records in the words an agent reads. Pure functions; instructions belong in `prompts`."""

from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from pathlib import PurePosixPath
from zoneinfo import ZoneInfo

from dobby.budget.ledger import CHECKING_SHARE
from dobby.choices.view import as_contract
from dobby.choices.wording import LEVEL_WORDS
from dobby.contract import (
    ActionStatus,
    ClauseOrigin,
    Deliverable,
    EffectiveLimits,
    Look,
    MaterialUse,
    Permission,
    Rule,
    SourceMode,
    SpendSummary,
    Used,
    Verb,
)
from dobby.jobs.instructions import lines_of
from dobby.sources.coverage import Reading
from dobby.sources.material_rows import Item
from dobby.store.tables import (
    ActionRow,
    BriefRow,
    ChoiceRow,
    ClauseRow,
    CommandRow,
    DecisionRow,
    QuestionRow,
    SourceRow,
)
from dobby.tools.base import in_one_line, outside
from dobby.tools.files import file_line
from dobby.tools.lists import action_line, decision_line
from dobby.tools.pointed import pointed_at
from dobby.tools.workspace import LOOKS, SUPPLIED

from .forecast import TimeLeft, in_words

_WRITTEN_AS_TEXT = (".md", ".txt")  # with write_deliverable
_USED = {Used.PAPER: "for paper", Used.ELSEWHERE: "for use in another program"}
_MOST_FILES = 40
_MOST_LAYOUTS = 12
FEWER_TOOLS = "reads too little at once for all tools, so it works without some."
OPEN_ACTIONS = (
    ActionStatus.PROPOSED,
    ActionStatus.APPROVED,
    ActionStatus.EXECUTING,
    ActionStatus.UNKNOWN,
)

_PERMISSIONS = {Permission.ALLOW: "allowed", Permission.ASK: "a person decides"}
_ORIGINS = {
    ClauseOrigin.READ: "read from their words",
    ClauseOrigin.WRITTEN: "their words",
    ClauseOrigin.CONFIRMED: "confirmed by the person",
    ClauseOrigin.KEPT: "a preference",
    ClauseOrigin.ASSUMED: "assumed",
}


def brief(
    row: BriefRow | None, clauses: Sequence[ClauseRow], in_force: Iterable[CommandRow] = ()
) -> str:
    """Each text once: a line that was read from words `in_force`, which are shown themselves, is
    only named there, by its number, until a person agrees to it."""
    lines = []
    if row is not None:
        named = (("Purpose", row.purpose), ("For", row.audience), ("Success", row.success))
        lines += [f"{name}: {text}" for name, text in named if text]
    shown = {command.id: command.number for command in in_force}
    for clause in clauses:
        if clause.active and not (
            clause.origin == ClauseOrigin.ASSUMED and clause.command_id in shown
        ):
            lines += [clause_line(clause), *_later_words(clause, shown)]
    return "\n".join(lines)


def _later_words(clause: ClauseRow, shown: Mapping[str, int]) -> list[str]:
    """What people said about a line since. It counts more than the line."""
    said = [
        f"i{shown[each['command_id']]}" if each["command_id"] in shown else f"“{each['words']}”"
        for each in clause.changed_by
    ]
    return [f"   Changed by what was said later: {', '.join(said)}"] if said else []


def clause_line(clause: ClauseRow) -> str:
    optional = "" if clause.required else ", optional"
    line = f"{clause.number}. [{_ORIGINS[clause.origin]}{optional}] {clause.text}"
    if not clause.how_checked:
        return line
    # A requirement often ends without a full stop, and then the two would read as one sentence.
    return f"{line}\n   Checked by: {clause.how_checked}"


def limits(limits: EffectiveLimits, zone: str) -> str:
    lines = []
    if limits.budget_usd is not None:
        kind = "" if limits.budget_firm else ", as a guide"
        lines.append(f"Money: ${limits.budget_usd:.2f}{kind}.")
    if limits.working_minutes is not None:
        lines.append(f"Working time: {limits.working_minutes} minutes.")
    if limits.deadline_at is not None:
        lines.append(f"Deadline: {moment(limits.deadline_at, zone)}.")
    if limits.source_mode == SourceMode.SUPPLIED_ONLY:
        lines.append("Sources: only what the person supplied. Leave unsupported points open.")
    if limits.as_of is not None:
        lines.append(f"Use nothing published after {moment(limits.as_of, zone)}.")
    if limits.freshness_days is not None:
        lines.append(f"Sources must be at most {limits.freshness_days} days old.")
    if limits.allowed_domains:
        lines.append(f"Only these sites: {', '.join(limits.allowed_domains)}.")
    if limits.blocked_domains:
        lines.append(f"Not these sites: {', '.join(limits.blocked_domains)}.")
    outside = (Verb.CHANGE, Verb.SHARE, Verb.PUBLISH, Verb.SPEND)
    said = [
        f"{verb} {_PERMISSIONS.get(limits.permissions.get(verb, Permission.ASK), 'not allowed')}"
        for verb in outside
    ]
    lines.append(f"Effects outside the workspace: {', '.join(said)}.")
    return "\n".join(lines)


def left(spend: SpendSummary, time: TimeLeft) -> str:
    parts = []
    if spend.limit_usd is not None:
        for_checking = spend.limit_usd * CHECKING_SHARE
        remaining = spend.limit_usd - for_checking - spend.round_usd - spend.reserved_usd
        kept = " for the work (the rest is kept for checking)" if for_checking else ""
        parts.append(f"${max(remaining, 0):.2f} of ${spend.limit_usd:.2f}{kept}")
    if time.working is not None:
        parts.append(f"{in_words(time.working).lower()} of working time")
    if time.deadline is not None:
        parts.append(f"{in_words(time.deadline).lower()} until the deadline")
    return "; ".join(parts)


def in_force(command: CommandRow, clauses: Sequence[ClauseRow]) -> str:
    """An instruction word for word, with its number, and the lines of the brief that Dobby read
    from it or that it changes."""
    lines = ", ".join(map(str, lines_of(command, clauses)))
    about = [f"round {command.round}"] if command.round > 1 else []
    about += [f"see line {lines}"] if lines else []
    about += [pointed] if (pointed := pointed_at(command, clauses)) else []
    new = "" if command.seen_at_step is not None else " New."
    return f"- i{command.number}, {', '.join([command.by, *about])}:{new} {command.text}"


def instruction(command: CommandRow, clauses: Sequence[ClauseRow]) -> str:
    """An instruction word for word, with the place the person marked."""
    about = pointed_at(command, clauses)
    place = f" ({about})" if about else ""
    return f"{command.by}{place}: {command.text}"


def decisions(rows: Sequence[DecisionRow]) -> list[str]:
    """Without what is for the person."""
    return [f"- {decision_line(row)}" for row in rows if not row.text.endswith(FEWER_TOOLS)]


def choices(rows: Iterable[ChoiceRow]) -> str:
    return "\n".join(f"- {choice(row)}" for row in rows)


def choice(row: ChoiceRow) -> str:
    """How a choice stands now: a person may have changed how much something counts."""
    now = as_contract(row)
    said = [
        f"{each.name} {LEVEL_WORDS[each.importance]} (set by {each.set_by}; keep it)"
        for each in now.criteria
        if each.set_by
    ]
    parts = [
        f"Choice {now.number}, “{in_one_line(now.question)}”: {now.result} {now.because}".strip(),
        f"The sentence that recommends is marked [^c{row.claim_number}].",
        f"{'; '.join(said)}." if said else "",
    ]
    return " ".join(filter(None, parts))


def material(items: Sequence[Item], read: Mapping[str, Reading], looks: Mapping[str, Look]) -> str:
    """One line for each item, never its text.

    Requests often do not mention what was attached, and then nobody would look for it.
    """
    lines = [file_line(item, read[item.letter].coverage) for item in items[:_MOST_FILES]]
    if len(items) > _MOST_FILES:
        lines.append(f"and {len(items) - _MOST_FILES} more; list_files names them all")
    if lines:
        lines.append(f"read_file opens each by its letter. Programs find them in {SUPPLIED}/.")
    lines += [_look(letter, look) for letter, look in looks.items()]
    return "\n".join(lines)


def _look(letter: str, look: Look) -> str:
    """Its names are somebody else's words, like everything else in the file."""
    colours = ", ".join(f"{each.name} {each.value}" for each in look.colours)
    said = [f"Colours: {colours}." if colours else ""]
    said.append(f"Titles in {look.heading.face}, text in {look.body.face}.")
    if look.layouts:
        said.append(f"Layouts: {', '.join(each.name for each in look.layouts[:_MOST_LAYOUTS])}.")
    ending = "pptx" if look.kind == "slides" else "docx"
    return (
        f"The look of {letter}. write_deliverable builds on it; programs start from "
        f"{LOOKS}/{letter}/base.{ending}, which is empty.\n"
        f"{outside(letter, ' '.join(filter(None, said)))}"
    )


def rules(items: Sequence[Item]) -> str:
    """Those of every item that has to be followed. What an agent must keep is never shortened."""
    return "\n".join(
        _rules(item) for item in items if item.use == MaterialUse.FOLLOW and item.row.rules
    )


def _rules(item: Item) -> str:
    """Somebody else wrote them. They say what the result has to be like, and permit nothing."""
    words = "\n".join(
        f"{number}. {rule.quote}{f' ({rule.place})' if rule.place else ''}"
        for number, rule in enumerate(map(Rule.model_validate, item.row.rules), start=1)
    )
    return f"From {item.letter}:\n{outside(item.letter, words)}"


def questions(rows: Iterable[QuestionRow], clauses: Sequence[ClauseRow] = ()) -> str:
    """Every open point that still counts, by the number under which it can be recorded again."""
    lines_by_id = {clause.id: clause for clause in clauses if clause.active}
    lines = []
    for row in rows:
        if row.replaced_by is not None:
            continue
        line = lines_by_id.get(row.clause_id or "")
        about = f"p{row.number}{f', about line {line.number}' if line else ''}. {row.text}"
        if row.answer is not None:
            lines.append(f"- {about} Answer from {row.answered_by}: {row.answer}")
        elif row.is_awaited:
            lines.append(f"- {about} [asked; the work cannot be finished without it]")
        elif row.is_open:
            state = "asked, not answered yet" if row.asked else "the person has not been asked"
            # The brief has the words already when they are those of its line.
            same = line is not None and line.text == row.assumption
            guess = f"what line {line.number} says" if line and same else row.assumption
            lines.append(f"- {about} [{state}] You assume: {guess}")
    return "\n".join(lines)


def sources(rows: Iterable[SourceRow]) -> list[str]:
    return [
        f"[source {row.number}] “{in_one_line(row.title)}”"
        f"{f', {row.published_at:%Y-%m-%d}' if row.published_at else ''}"
        f" ({row.url or row.kind.value}, {row.size_chars:,} characters)"
        for row in rows
    ]


def deliverables(items: Iterable[Deliverable]) -> str:
    """What exists of each. Locked passages are quoted whole, because they must survive."""
    lines = []
    for item in items:
        lines.append(f"- {item.filename} ({item.kind}, “{item.title}”): {_state(item)}")
        if promised := _promised(item):
            lines.append(f"  It is {promised}.")
        if item.stale_reason:
            lines.append(f"  Needs correcting: {item.stale_reason}")
        lines += [f"  {fixed(lock.text, removed=lock.removed)}" for lock in item.locked]
    return "\n".join(lines)


def fixed(text: str, *, removed: bool) -> str:
    return f"{'Do not bring back' if removed else 'Keep word for word'}: “{text}”"


def _promised(item: Deliverable) -> str:
    """What it owes to the material, by letter, and where it is used if not in Dobby."""
    said = []
    if item.base:
        fault = ", in which the fault is gone" if item.repairs else ""
        said.append(f"a changed copy of {item.base}{fault}")
    if item.look:
        said.append(f"in the look of {item.look}")
    if item.covers:
        said.append(f"to deal with all of {' and '.join(item.covers)}, read to the end")
    if item.used in _USED:
        said.append(_USED[item.used])
    return "; ".join(said)


def _state(item: Deliverable) -> str:
    if item.current_version:
        return f"version {item.current_version}"
    ending = PurePosixPath(item.filename).suffix
    if ending in _WRITTEN_AS_TEXT:
        return "not written yet"
    if ending == ".html":  # short ones are written, and others built by a program
        return "not made yet; write_deliverable or register_file with this name fills it"
    if ending == ".zip":  # which we make of the folder that was handed over
        return "not made yet; register_file with the folder that holds it fills it"
    return "not made yet; register_file with a file of this name fills it"


def actions(rows: Sequence[ActionRow]) -> list[str]:
    """Those that are settled first, because the others matter now and must stay in view."""
    settled = [row for row in rows if row.status not in OPEN_ACTIONS]
    still_open = [row for row in rows if row.status in OPEN_ACTIONS]
    return [f"- {action_line(row)}" for row in (*settled, *still_open)]


def moment(at: datetime, zone: str) -> str:
    return f"{at.astimezone(ZoneInfo(zone)):%A %d %B %Y, %H:%M} ({zone})"
