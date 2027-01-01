"""Splits Markdown into the units a reader takes in: sentences, list items, table cells.

Everything is given as offsets into the original text, because marks have to point into it.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass, replace
from enum import StrEnum

_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})\s*(\w*)", re.MULTILINE)
_INLINE_CODE = re.compile(r"(`+)(?!`)(?:[^\n]|\n(?!\s*\n))*?(?<!`)\1(?!`)")
_SHOWN_FENCES = {
    "chart",
    "table",
    "copy",
}  # their content is shown to the reader, so it may be cited

_HEADING = re.compile(r"\s{0,3}#{1,6}\s+")
_ITEM = re.compile(r"\s*(?:[-*+]|\d{1,3}[.)])\s+(?:\[[ xX]\]\s+)?")
_QUOTE = re.compile(r"\s{0,3}>\s?")
_RULE = re.compile(r"\s{0,3}(?:[-*_]\s*){3,}$|\s{0,3}=+\s*$")
_TABLE_RULE = re.compile(r"\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$")
_CELL = re.compile(r"(?:\\\||[^|])+")

# A stop, possibly inside closing marks and followed by citation markers, then a new beginning.
_END = re.compile(r"[.!?…]+[\"”’»)\]*_]*(?:\[\^\w+\])*(?=\s+[\"“‘«(\[*_]*[^\Wa-z_]|\s*$)|[。！？]+")
_ABBREVIATION = re.compile(
    r"\b(?:(?-i:[A-Z])|Mr|Mrs|Ms|Dr|Prof|St|vs|approx|ca|cf|al|etc|Inc|Ltd|Co|Corp|dept|est|"
    r"e\.g|i\.e|z\.B|bzw)\.$",
    re.IGNORECASE,
)
_BEFORE_NUMBER = re.compile(r"\b(?:Nos?|Figs?|Eq|Sec|Ch|Vol|pp?|Nr|Abb|Kap)\.$", re.IGNORECASE)
_GERMAN_ORDINAL = re.compile(  # "3. Mai", "2. Quartal"
    r"\b\d{1,2}\.\s+(?:Januar|Februar|März|April|Mai|Juni|Juli|August|September|Oktober|November|"
    r"Dezember|Jan|Feb|Apr|Jun|Jul|Aug|Sept?|Okt|Nov|Dez|Quartal|Halbjahr|Jahrhundert|Platz|"
    r"Etage|Auflage)\b"
)
_WORKBOOK_CELL = re.compile(  # as the words of a workbook are written: "Costs!B4: 104"
    r"^(?P<sheet>[^\n!]{1,80})!(?P<column>[A-Z]{1,3})(?P<row>\d{1,7}): (?P<value>.*)$",
    re.MULTILINE,
)


class BlockKind(StrEnum):
    PROSE = "prose"
    ITEM = "item"
    HEADING = "heading"
    CELL = "cell"


@dataclass(frozen=True)
class Block:
    kind: BlockKind
    start: int
    end: int
    row: int = 0  # for cells: which row of the table, 0 for its heading
    column: int = 0
    table: int = -1  # for cells: where their table starts


def without_code(text: str) -> str:
    """The same text with code blanked out, so that offsets stay the same."""
    parts, position = [], 0
    while opening := _FENCE.search(text, position):
        fence, language = opening.group(1), opening.group(2).lower()
        closing = re.compile(rf"^ {{0,3}}{fence[0]}{{{len(fence)},}}\s*$", re.MULTILINE).search(
            text, opening.end()
        )
        end = closing.end() if closing else len(text)
        parts.append(_without_inline_code(text[position : opening.start()]))
        if language in _SHOWN_FENCES:
            body = opening.end(), closing.start() if closing else len(text)
            parts += [_blank(opening.group()), text[slice(*body)], _blank(text[body[1] : end])]
        else:
            parts.append(_blank(text[opening.start() : end]))
        position = end
    parts.append(_without_inline_code(text[position:]))
    return "".join(parts)


def _without_inline_code(text: str) -> str:
    return _INLINE_CODE.sub(lambda match: _blank(match.group()), text)


def _blank(text: str) -> str:
    return re.sub(r"[^\n]", " ", text)


def blocks(text: str) -> Iterator[Block]:
    """The blocks of `without_code(text)`, in order."""
    return _workbook_blocks(text) if _WORKBOOK_CELL.match(text) else _markdown_blocks(text)


def _workbook_blocks(text: str) -> Iterator[Block]:
    """Every line is a cell. The first row of a sheet is taken for its headings."""
    sheet, table, top = "", -1, 0
    for cell in _WORKBOOK_CELL.finditer(text):
        if cell["sheet"] != sheet:
            sheet, table, top = cell["sheet"], cell.start(), int(cell["row"])
        spot = _trimmed(text, BlockKind.CELL, *cell.span("value"))
        row, column = int(cell["row"]) - top, _column(cell["column"])
        yield replace(spot, row=row, column=column, table=table)


def _markdown_blocks(text: str) -> Iterator[Block]:
    lines = [(match.start(), match.end()) for match in re.finditer(r"[^\n]+", text)]
    open_block: tuple[BlockKind, int, int] | None = None
    table, row, previous_end = -1, 0, -1

    def finish() -> Iterator[Block]:
        if open_block and text[open_block[1] : open_block[2]].strip():
            yield _trimmed(text, *open_block)

    for start, end in lines:
        line = text[start:end]
        if start > previous_end + 1 or not line.strip():  # a blank line came before
            yield from finish()
            open_block, table = None, -1
        previous_end = end
        if not line.strip():
            continue
        if "|" in line and (table >= 0 or _starts_table(text, end)):
            yield from finish()
            open_block = None
            table, row = (start, 0) if table < 0 else (table, row + 1)
            if not _TABLE_RULE.match(line):
                yield from _cells(text, start, end, row, table)
        elif _RULE.match(line):
            yield from finish()
            open_block, table = None, -1
        elif heading := _HEADING.match(line):
            yield from finish()
            open_block = None
            yield _trimmed(text, BlockKind.HEADING, start + heading.end(), end)
        elif item := _ITEM.match(line):
            yield from finish()
            open_block = (BlockKind.ITEM, start + item.end(), end)
        elif open_block:
            open_block = (open_block[0], open_block[1], end)
        else:
            quote = _QUOTE.match(line)
            open_block = (BlockKind.PROSE, start + (quote.end() if quote else 0), end)
    yield from finish()


def _starts_table(text: str, end: int) -> bool:
    line_end = text.find("\n", end + 1)
    following = text[end + 1 : line_end if line_end >= 0 else len(text)]
    return "-" in following and _TABLE_RULE.match(following) is not None


def _column(letters: str) -> int:
    number = 0
    for letter in letters:
        number = number * 26 + ord(letter) - 64
    return number - 1


def _cells(text: str, start: int, end: int, row: int, table: int) -> Iterator[Block]:
    """Those with words. An empty one counts too, as in the corner of most comparisons."""
    column, previous = -1 if text[start:end].lstrip().startswith("|") else 0, start
    for match in _CELL.finditer(text, start, end):
        column += match.start() - previous  # a bar for each step
        previous = match.end()
        cell = _trimmed(text, BlockKind.CELL, *match.span())
        if cell.start < cell.end:
            yield Block(cell.kind, cell.start, cell.end, row, column, table)


def _trimmed(text: str, kind: BlockKind, start: int, end: int) -> Block:
    piece = text[start:end]
    first = start + len(piece) - len(piece.lstrip())
    return Block(kind, first, max(first, end - len(piece) + len(piece.rstrip())))


def sentences(text: str, start: int, end: int) -> Iterator[tuple[int, int]]:
    """Each sentence of a block, including the markers that follow its full stop."""
    first = start
    for match in _END.finditer(text, start, end):
        if match.end() < end and _goes_on(text, max(first, match.start() - 8), match):
            continue
        yield first, match.end()
        first = match.end()
        while first < end and text[first].isspace():
            first += 1
    if first < end:
        yield first, end


def _goes_on(text: str, first: int, stop: re.Match[str]) -> bool:
    """Whether this full stop belongs to a word instead of ending the sentence."""
    word_end = stop.start() + 1
    if _ABBREVIATION.search(text, first, word_end):
        return True
    if _BEFORE_NUMBER.search(text, first, word_end):
        return text[stop.end() : stop.end() + 2].strip()[:1].isdigit()
    return any(
        ordinal.start() < stop.start() < ordinal.end()
        for ordinal in _GERMAN_ORDINAL.finditer(text, first, stop.end() + 16)
    )
