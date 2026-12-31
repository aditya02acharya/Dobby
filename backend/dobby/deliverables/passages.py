"""Compares versions of a text: what changed, how two people's changes fit together, and whether
the wording a person decided on is still there.
"""

import difflib
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from dobby.contract import DiffPart
from dobby.evidence.locate import places
from dobby.evidence.marks import without_markers

# A sentence with the space after it, or the rest of a line, or empty lines.
_UNIT = re.compile(
    r"[^\n]*?[.!?…][)\]\"”’*_]*(?:\[\^c\d+\])*(?:[ \t]+|(?=\n))|[^\n]+|\n+", re.MULTILINE
)
_WORD = re.compile(r"\[\^c\d+\]|\w+|\s+|[^\w\s]")
_LETTER = re.compile(r"\w")
_MANY_UNITS = 2_000  # from here on, units that occur everywhere no longer start a match
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_MOST_NAMED = 5  # changed paragraphs
_BEGINNING = 80  # characters of one
_WORDS_WORTH_KEEPING_OUT = 4  # a shorter deletion is a matter of style


@dataclass(frozen=True)
class Edit:
    """Units `start` to `end` of the older text became `new`."""

    start: int
    end: int
    new: list[str]


@dataclass(frozen=True)
class Merged:
    text: str
    given_up: list[str]  # what the other side wrote in places the person changed as well


@dataclass(frozen=True)
class Changes:
    """What a person's edit says about later versions."""

    written: list[str]  # passages as they stand after the edit
    removed: list[str]


def units(text: str) -> list[str]:
    """Sentences and line breaks. Joined, they are the text again."""
    return _UNIT.findall(text)


def _steps(before: Sequence[str], after: Sequence[str]) -> Iterator[tuple[str, int, int, int, int]]:
    """How one becomes the other, as `SequenceMatcher.get_opcodes` puts it.

    The matcher compares every line break with every other one, which takes minutes for a long
    table. Most edits touch one place, so the same start and end are set aside first.
    """
    shorter = min(len(before), len(after))
    head = next((at for at in range(shorter) if before[at] != after[at]), shorter)
    rest = shorter - head
    tail = next((at for at in range(rest) if before[-1 - at] != after[-1 - at]), rest)
    old, new = before[head : len(before) - tail], after[head : len(after) - tail]
    if head:
        yield "equal", 0, head, 0, head
    matcher = difflib.SequenceMatcher(None, old, new, autojunk=len(new) > _MANY_UNITS)
    for tag, start, end, first, last in matcher.get_opcodes():
        yield tag, head + start, head + end, head + first, head + last
    if tail:
        yield "equal", len(before) - tail, len(before), len(after) - tail, len(after)


def edits(before: Sequence[str], after: Sequence[str]) -> list[Edit]:
    found: list[Edit] = []
    for tag, start, end, first, last in _steps(before, after):
        if tag == "equal":
            continue
        if end - start == last - first:  # as many sentences as before: each replaces its own
            pairs = zip(range(start, end), after[first:last], strict=True)
            found += [Edit(at, at + 1, [new]) for at, new in pairs if before[at] != new]
        else:
            found.append(Edit(start, end, list(after[first:last])))
    return found


# --- Merging -------------------------------------------------------------------------------


def merge(base: str, person: str, other: str) -> Merged:
    """Both changes to `base`. Where they touch the same sentence, the person's stands."""
    old = units(base)
    theirs, ours = edits(old, units(other)), edits(old, units(person))
    kept: list[Edit] = []
    given_up: list[str] = []
    for edit in theirs:
        rivals = [each for each in ours if _touch(edit, each)]
        if not rivals:
            kept.append(edit)
        elif "".join(edit.new).strip() and all(each != edit for each in rivals):
            given_up.append("".join(edit.new).strip())
    parts: list[str] = []
    position = 0
    for edit in sorted([*kept, *ours], key=lambda each: (each.start, each.end)):
        parts += old[position : edit.start]
        parts += edit.new
        position = edit.end
    parts += old[position:]
    return Merged("".join(parts), given_up)


def _touch(one: Edit, two: Edit) -> bool:
    if one.start == two.start:
        return True
    return one.start < two.end and two.start < one.end


# --- Comparing -------------------------------------------------------------------------------


def compare(before: str, after: str) -> list[DiffPart]:
    """Sentence by sentence first, which is quick for long texts, then word by word."""
    old, new = units(before), units(after)
    parts: list[DiffPart] = []
    for tag, start, end, first, last in _steps(old, new):
        gone, come = "".join(old[start:end]), "".join(new[first:last])
        parts += _words(gone, come) if tag == "replace" else [_part(gone, come)]
    return _joined(parts)


def changed_paragraphs(before: str, after: str) -> tuple[int, int, list[str]]:
    """How many paragraphs changed, out of how many, and how the first of them begin."""
    old, new = paragraphs(before), paragraphs(after)
    changed, same, first = 0, 0, []
    for tag, start, end, begin, until in _steps(old, new):
        if tag == "equal":
            same += until - begin
            continue
        changed += max(end - start, until - begin)
        first += [_beginning(each) for each in new[begin:until] or old[start:end]]
    return changed, changed + same, first[:_MOST_NAMED]


def _beginning(paragraph: str) -> str:
    plain = without_markers(paragraph).strip("#>*- ")
    return plain if len(plain) <= _BEGINNING else f"{plain[: _BEGINNING - 1].rstrip()}…"


def missing(text: str, stored: str) -> list[str]:
    """Sentences that were written and are not in what was stored, because a person had changed
    the same ones."""
    there = {each.strip() for each in units(stored)}
    return [each for unit in units(text) if (each := unit.strip()) and each not in there]


def _words(before: str, after: str) -> list[DiffPart]:
    old, new = _WORD.findall(before), _WORD.findall(after)
    matcher = difflib.SequenceMatcher(None, old, new, autojunk=False)
    if matcher.ratio() < 0.4:  # another sentence, not the same one with other words
        return [_part(before, after)]
    return [
        _part("".join(old[start:end]), "".join(new[first:last]))
        for _, start, end, first, last in matcher.get_opcodes()
    ]


def _part(before: str, after: str) -> DiffPart:
    if before == after:
        kind = "same"
    elif not before:
        kind = "added"
    elif not after:
        kind = "removed"
    else:
        kind = "changed"
    return DiffPart(kind=kind, before=before, after=after)


def _joined(parts: Sequence[DiffPart]) -> list[DiffPart]:
    """Two changes with only a space between them read better as one."""
    joined: list[DiffPart] = []
    for part in parts:
        gap = joined[-1] if joined else None
        behind = joined[-2] if len(joined) > 1 else None
        if gap and gap.kind == part.kind == "same":
            joined[-1] = _part(gap.before + part.before, gap.after + part.after)
        elif (
            gap
            and behind
            and part.kind != "same"
            and behind.kind != "same"
            and gap.kind == "same"
            and gap.after == " "
        ):
            joined[-2:] = [
                _part(
                    behind.before + gap.before + part.before, behind.after + gap.after + part.after
                )
            ]
        elif part.before or part.after:
            joined.append(part)
    return joined


# --- What a person decided on -------------------------------------------------------------------


def changes(before: str, after: str) -> Changes:
    old, new = units(before), units(after)
    written: list[str] = []
    removed: list[str] = []
    for tag, start, end, first, last in _steps(old, new):
        if tag in ("replace", "insert"):
            written += paragraphs("".join(new[first:last]))
        elif tag == "delete":
            gone = paragraphs("".join(old[start:end]))
            removed += [
                each
                for each in gone
                if len(without_markers(each).split()) >= _WORDS_WORTH_KEEPING_OUT
            ]
    return Changes(written, [each for each in removed if not holds(after, each)])


def paragraphs(text: str) -> list[str]:
    return [line.strip() for line in text.split("\n") if _LETTER.search(line)]


def holds(text: str, passage: str) -> bool:
    """Whether the words are there for a reader, whatever happened to line breaks and markers.

    They have to stand on their own: "Total: 10" is not in "Total: 104".
    """
    wanted = _bare(passage)
    return not wanted or bool(places(_bare(text), wanted))


def _bare(text: str) -> str:
    return " ".join(without_markers(COMMENT.sub("", text)).split())
