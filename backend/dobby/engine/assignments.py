"""What an assistant is given. Pure functions.

The lead names lines, sources, facts and material by number, and code copies them in word for
word. So what the person asked for does not depend on how the lead retells it.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from dobby.core.tokens import shorten
from dobby.sources.material_rows import Item, named
from dobby.sources.opened import Slice
from dobby.store.tables import ClaimRow, ClauseRow, FactRow
from dobby.tools.base import in_one_line, outside
from dobby.tools.files import file_line
from dobby.tools.finishing import Assignment

_SOURCE = re.compile(r"\s*\[?(?:source\s+)?(\d{1,6})\]?\s*(?::\s*(.+?)\s*)?", re.IGNORECASE)
_CLAIM = re.compile(r"\s*\[?\^?c(\d{1,6})\]?\s*", re.IGNORECASE)
_MOST = 4_000  # tokens for all passages
_SHARE = 0.08  # of the window at most


@dataclass(frozen=True)
class Known:
    """What the job has that an assignment can name."""

    clauses: Sequence[ClauseRow]
    sources: Mapping[int, str]  # number and title
    claims: Sequence[ClaimRow]
    facts: Sequence[FactRow]
    items: Sequence[Item]


def source_named(text: str) -> tuple[int, str] | None:
    """ "7" and "7: Costs", also with the word "source" before it."""
    found = _SOURCE.fullmatch(text)
    return (int(found[1]), found[2] or "") if found else None


def unknown(assignment: Assignment, known: Known) -> list[str]:
    """What it names and the job does not have, in words for the lead."""
    lines = {clause.number for clause in known.clauses if clause.active}
    wrong = [f"line {number}" for number in assignment.lines if number not in lines]
    for text in assignment.sources:
        source = source_named(text)
        if source is None or source[0] not in known.sources:
            wrong.append(_unknown("source", text))
    wrong += [_unknown("fact", text) for text in assignment.facts if _fact(text, known) is None]
    wrong += [
        _unknown("material", text)
        for text in assignment.materials
        if named(known.items, text) is None
    ]
    return wrong


def _unknown(what: str, name: str) -> str:
    return f"{what} “{in_one_line(name, 60)}”"


def letters(assignment: Assignment, known: Known) -> list[str]:
    """Of the material it names."""
    found = [named(known.items, text) for text in assignment.materials]
    return list(dict.fromkeys(item.letter for item, _ in filter(None, found)))


def written(
    assignment: Assignment,
    known: Known,
    *,
    passages: Sequence[Slice],
    others: Sequence[str],
    window: int,
) -> str:
    """The first message of the assistant. The whole brief, the limits and what people have said
    since are shown to it anyway, as to every agent."""
    parts = [assignment.task.strip()]
    if assignment.report.strip():
        parts.append(f"The report should look like this:\n{assignment.report.strip()}")
    wanted = set(assignment.lines)
    if lines := [f"{row.number}. {row.text}" for row in known.clauses if row.number in wanted]:
        parts.append("\n".join(["It is about these lines of the brief:", *lines]))
    if facts := [found for text in assignment.facts if (found := _fact(text, known))]:
        parts.append("\n".join(["Known already:", *(f"- {fact}" for fact in facts)]))
    items = [found[0] for text in assignment.materials if (found := named(known.items, text))]
    if items:
        parts.append("\n".join(["Material for it:", *dict.fromkeys(map(file_line, items))]))
    if assignment.sources:
        parts.append(_sources(assignment, known, passages, min(_MOST, int(window * _SHARE))))
    if others:
        names = ", ".join(f"“{title}”" for title in others)
        parts.append(f"Others work on {names}. Leave that to them.")
    return "\n\n".join(parts)


def _sources(assignment: Assignment, known: Known, passages: Sequence[Slice], tokens: int) -> str:
    lines = ["Sources for it, opened already. read_source shows the rest of each:"]
    numbers = [source[0] for text in assignment.sources if (source := source_named(text))]
    lines += [
        f"- [source {number}] “{in_one_line(known.sources[number])}”"
        for number in dict.fromkeys(numbers)
    ]
    share = tokens // max(1, len(passages))
    for part in passages:
        text = shorten(part.text, share, "\n[There is more.]")
        lines.append(f"From source {part.source.number}, {in_one_line(part.section)}:")
        lines.append(outside(f"source {part.source.number}", text))
    return "\n".join(lines)


def _fact(text: str, known: Known) -> str | None:
    if found := _CLAIM.fullmatch(text):
        number = int(found[1])
        claim = next((each for each in known.claims if each.number == number), None)
        return f"{claim.text} [^c{number}]" if claim else None
    fact = next((each for each in known.facts if each.key == text.strip()), None)
    return f"{fact.key}: {fact.value} {fact.unit}".strip() if fact else None
