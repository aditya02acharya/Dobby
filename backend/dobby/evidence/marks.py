"""Which words of a deliverable each claim stands behind, and which words no claim does.

The agent writes `[^c12]` after a statement. Everything here is worked out from where those markers
are, never asked of a model.
"""

import re
from bisect import bisect_left
from collections import defaultdict
from collections.abc import Callable, Collection, Iterator
from dataclasses import dataclass, field
from itertools import pairwise

from dobby.contract import ClaimMark

from .figures import dates, figures
from .sentences import Block, BlockKind, blocks, sentences, without_code

MARKER = re.compile(r"\[\^c(\d{1,9})\]")
_LEADING = re.compile(r"[\s,;:.)\]*_–—-]*(?:(?:and|but|while|und|et|y)\s+)?", re.IGNORECASE)
_NOT_FACTS = re.compile(  # numbers that only find the way around a document
    r"\b(?:section|chapter|table|figure|fig|step|phase|part|page|pages|slide|appendix|option|"
    r"version|line|question|note|item)s?\.?\s+\d+(?:[.,]\d+)*(?:\s*(?:[-–]|to|and)\s*\d+)?",
    re.IGNORECASE,
)
_SOURCE_NOTE = re.compile(r"[*_(]*(?:source|note|quelle|table)", re.IGNORECASE)
_NAME = re.compile(
    r"(?<=[\w,;:)] )(?:[A-Z][\w’'&-]+)(?: (?:of|the|de|van|von) )?(?: ?[A-Z][\w’'&-]+)+"
)


@dataclass(frozen=True)
class Statement:
    """A claim as a deliverable puts it. Offsets are Python's."""

    claim_number: int
    words: str
    sentence: str  # the whole sentence or table row, without markers
    start: int
    end: int
    marker_end: int


@dataclass(frozen=True)
class Uncited:
    """A sentence that states something checkable without a marker of its own."""

    text: str
    start: int  # UTF-16 offsets into the text, as in `ClaimMark`
    end: int
    why: str  # "figure" | "date" | "name", the strongest that applies


@dataclass(frozen=True)
class NotedTable:
    rows: list[dict[int, str]]  # by column; the first row is the heading
    claim_numbers: list[int]  # those in its source note


@dataclass(frozen=True)
class CitationReport:
    """How the markers in one deliverable relate to the claims of its job."""

    marks: list[ClaimMark] = field(default_factory=list)
    orphans: list[int] = field(default_factory=list)  # markers without a claim
    unused: list[int] = field(default_factory=list)  # claims no deliverable refers to
    uncited: list[Uncited] = field(default_factory=list)


def markers(text: str) -> list[int]:
    """Claim numbers in the order they are first used."""
    return list(dict.fromkeys(int(match[1]) for match in MARKER.finditer(without_code(text))))


def without_markers(text: str) -> str:
    return MARKER.sub("", text)


def claim_marks(text: str) -> list[ClaimMark]:
    utf16 = utf16_offsets(text)
    return [
        ClaimMark(
            claim_number=statement.claim_number,
            start=utf16(statement.start),
            end=utf16(statement.end),
            marker_end=utf16(statement.marker_end),
        )
        for statement in statements(text)
    ]


def statements(text: str) -> list[Statement]:
    visible = without_code(text)
    found = []
    every_block = list(blocks(visible))
    rows = _rows(every_block)
    for block in every_block:
        if block.table >= 0:
            if _cited(visible, block):
                heads, cells = rows.get((block.table, 0), []), rows[block.table, block.row]
                row = _row_in_words(visible, heads if block.row else [], cells)
                found += _statements_in(visible, block.start, block.end, row)
            continue
        for start, end in sentences(visible, block.start, block.end):
            found += _statements_in(visible, start, end, plain_words(visible[start:end]))
    return found


def _rows(every_block: list[Block]) -> dict[tuple[int, int], list[Block]]:
    """The cells of each table row, by table and row."""
    rows: dict[tuple[int, int], list[Block]] = defaultdict(list)
    for block in every_block:
        if block.table >= 0:
            rows[block.table, block.row].append(block)
    return rows


def _row_in_words(text: str, heads: list[Block], cells: list[Block]) -> str:
    """A cell says nothing without its row: "Depot: Harrow Lane; Buses: 41"."""
    names = {head.column: plain_words(text[head.start : head.end]) for head in heads}
    parts = []
    for cell in cells:
        name, words = names.get(cell.column, ""), plain_words(text[cell.start : cell.end])
        parts.append(f"{name}: {words}" if name else words)
    return "; ".join(parts)


def _statements_in(text: str, start: int, end: int, sentence: str) -> Iterator[Statement]:
    """Markers that follow each other share the words before the first of them."""
    words_start, words_end, previous = start, start, start
    for marker in MARKER.finditer(text, start, end):
        between = text[previous : marker.start()]
        if between.strip(" .,;"):
            leading = _LEADING.match(text, previous, marker.start())
            words_start = leading.end() if leading and previous > start else previous
            words_end = marker.start() - len(between) + len(between.rstrip())
        previous = marker.end()
        words = plain_words(text[words_start:words_end])
        yield Statement(int(marker[1]), words, sentence, words_start, words_end, marker.end())


def uncited(text: str) -> list[Uncited]:
    """Sentences with a figure, a date or a name and no marker. Whether each needs one is for a
    check to decide: some are the person's own numbers."""
    visible = without_code(text)
    utf16 = utf16_offsets(text)
    every_block = list(blocks(visible))
    cells = [block for block in every_block if block.table >= 0]
    cited_rows = {(cell.table, cell.row) for cell in cells if _cited(visible, cell)}
    cited_tables = _tables_with_source(visible, every_block)
    found = []
    for block in every_block:
        if block.kind is BlockKind.HEADING:
            continue
        if block.table >= 0:
            covered = {(block.table, block.row), (block.table, 0)} & cited_rows
            if block.row == 0 or covered or block.table in cited_tables:
                continue
        for start, end in sentences(visible, block.start, block.end):
            why = _why_checkable(MARKER.sub("", visible[start:end]))
            if why and not MARKER.search(visible, start, end):
                found.append(
                    Uncited(plain_words(visible[start:end]), utf16(start), utf16(end), why)
                )
    return found


def noted_tables(text: str) -> list[NotedTable]:
    """Tables that rest on one source note as a whole, instead of on markers in their rows."""
    visible = without_code(text)
    every_block = list(blocks(visible))
    rows = _rows(every_block)
    found = []
    for table, note in _source_notes(visible, every_block):
        own = [cells for (start, _), cells in rows.items() if start == table.table]
        # A row with a marker of its own is a statement, like any sentence with one.
        resting = [row for row in own if not any(_cited(visible, cell) for cell in row)]
        words = [{c.column: plain_words(visible[c.start : c.end]) for c in row} for row in resting]
        found.append(NotedTable(words, markers(visible[note.start : note.end])))
    return found


def _cited(text: str, block: Block) -> bool:
    return MARKER.search(text, block.start, block.end) is not None


def _tables_with_source(text: str, every_block: list[Block]) -> set[int]:
    return {table.table for table, _ in _source_notes(text, every_block)}


def _source_notes(text: str, every_block: list[Block]) -> list[tuple[Block, Block]]:
    """A cell of each table with the cited note, such as "Source: annual report [^c4]", that
    stands directly before or after it."""
    return [
        (table, note)
        for block, following in pairwise(every_block)
        for table, note in ((block, following), (following, block))
        if table.table >= 0
        and note.table != table.table
        and _cited(text, note)
        and _SOURCE_NOTE.match(text, note.start)
    ]


def _why_checkable(sentence: str) -> str:
    rest = _NOT_FACTS.sub("", sentence)
    if figures(rest):
        return "figure"
    if dates(rest):
        return "date"
    return "name" if _NAME.search(rest) else ""


def report(text: str, known: Collection[int], unused: list[int]) -> CitationReport:
    return CitationReport(
        marks=claim_marks(text),
        orphans=[number for number in markers(text) if number not in known],
        unused=unused,
        uncited=uncited(text),
    )


def utf16_offsets(text: str) -> Callable[[int], int]:
    """Converts Python offsets to JavaScript's, where characters such as emoji count twice."""
    if text.isascii():
        return lambda offset: offset
    wide = [position for position, character in enumerate(text) if ord(character) > 0xFFFF]
    return lambda offset: offset + bisect_left(wide, offset)


def plain_words(text: str) -> str:
    """As a reader sees them: without citation markers, emphasis and link targets."""
    text = re.sub(r"!?\[([^\]^]+)\]\([^)\s]*(?:\s\"[^\"]*\")?\)", r"\1", MARKER.sub("", text))
    text = re.sub(r"(?<!\w)[*_~]{1,3}|[*_~]{1,3}(?!\w)|\n\s*>", " ", text)
    return re.sub(r"\s+([.,;:!?])", r"\1", " ".join(text.split()))
