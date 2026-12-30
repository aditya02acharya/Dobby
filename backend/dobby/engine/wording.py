"""Records in the words an agent reads. Pure functions; instructions belong in `prompts`."""

from collections.abc import Iterable, Sequence
from datetime import datetime
from zoneinfo import ZoneInfo

from dobby.budget.ledger import CHECKING_SHARE
from dobby.contract import (
    ClauseOrigin,
    CommandKind,
    Deliverable,
    EffectiveLimits,
    Permission,
    SourceMode,
    SpendSummary,
    Verb,
)
from dobby.store.tables import (
    ActionRow,
    BriefRow,
    ClauseRow,
    CommandRow,
    DecisionRow,
    QuestionRow,
    SourceRow,
)
from dobby.tools.base import in_one_line

from .forecast import TimeLeft, in_words

_PERMISSIONS = {Permission.ALLOW: "allowed", Permission.ASK: "a person decides"}
_ORIGINS = {
    ClauseOrigin.STATED: "stated",
    ClauseOrigin.ASSUMED: "assumed",
    ClauseOrigin.AMENDED: "changed by the person after work began",
}


def brief(row: BriefRow | None, clauses: Sequence[ClauseRow]) -> str:
    lines = []
    if row is not None:
        named = (("Purpose", row.purpose), ("For", row.audience), ("Success", row.success))
        lines += [f"{name}: {text}" for name, text in named if text]
    lines += [clause_line(clause) for clause in clauses if clause.active]
    return "\n".join(lines)


def clause_line(clause: ClauseRow) -> str:
    optional = "" if clause.required else ", optional"
    checked = f" Checked by: {clause.how_checked}" if clause.how_checked else ""
    return f"{clause.number}. [{_ORIGINS[clause.origin]}{optional}] {clause.text}{checked}"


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
        remaining = spend.limit_usd - for_checking - spend.spent_usd - spend.reserved_usd
        parts.append(f"${max(remaining, 0):.2f} of ${spend.limit_usd:.2f}")
    if time.working is not None:
        parts.append(f"{in_words(time.working).lower()} of working time")
    if time.deadline is not None:
        parts.append(f"{in_words(time.deadline).lower()} until the deadline")
    return "; ".join(parts)


def corrections(commands: Iterable[CommandRow], clauses: Sequence[ClauseRow]) -> str:
    return "\n".join(
        f"- {instruction(command, clauses)}"
        for command in commands
        if command.kind in (CommandKind.STEER, CommandKind.REVISE)
    )


def instruction(command: CommandRow, clauses: Sequence[ClauseRow]) -> str:
    """An instruction word for word, with the place the person marked."""
    about = []
    clause = next((clause for clause in clauses if clause.id == command.clause_id), None)
    if clause is not None:
        about.append(f"about line {clause.number} of the brief")
    if command.passage:
        about.append(f"about the passage “{command.passage}”")
    place = f" ({', '.join(about)})" if about else ""
    return f"{command.by}{place}: {command.text}"


def decisions(rows: Iterable[DecisionRow]) -> str:
    return "\n".join(
        f"- {row.text}{f' Because: {row.rationale}' if row.rationale else ''} ({row.by})"
        for row in rows
    )


def questions(rows: Iterable[QuestionRow]) -> str:
    lines = []
    for row in rows:
        if row.answer is not None:
            lines.append(f"- {row.text} Answer from {row.answered_by}: {row.answer}")
        else:
            assumed = f" Until then: {row.assumption}" if row.assumption else ""
            waits = "not answered yet, and the work cannot be finished without it"
            lines.append(f"- {row.text} [{waits if row.blocking else 'not answered yet'}]{assumed}")
    return "\n".join(lines)


def sources(rows: Iterable[SourceRow]) -> str:
    return "\n".join(
        f"[source {row.number}] “{in_one_line(row.title)}”"
        f"{f', {row.published_at:%Y-%m-%d}' if row.published_at else ''}"
        f" ({row.url or row.kind.value}, {row.size_chars:,} characters)"
        for row in rows
    )


def deliverables(items: Iterable[Deliverable]) -> str:
    """What exists of each. Locked passages are quoted whole, because they must survive."""
    lines = []
    for item in items:
        state = f"version {item.current_version}" if item.current_version else "not written yet"
        lines.append(f"- {item.filename} ({item.kind}, “{item.title}”): {state}")
        if item.stale_reason:
            lines.append(f"  Needs correcting: {item.stale_reason}")
        lines += [
            f"  {'Do not bring back' if lock.removed else 'Keep word for word'}: “{lock.text}”"
            for lock in item.locked
        ]
    return "\n".join(lines)


def actions(rows: Iterable[ActionRow]) -> str:
    return "\n".join(f"- {row.title} to {row.destination}: {row.status}" for row in rows)


def moment(at: datetime, zone: str) -> str:
    return f"{at.astimezone(ZoneInfo(zone)):%A %d %B %Y, %H:%M} ({zone})"
