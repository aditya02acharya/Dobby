"""Plans a presentation: what goes on which slide, and how large the words can be."""

import math
import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from enum import Enum, auto

from .tree import (
    Block,
    ChartBlock,
    Code,
    Heading,
    ListBlock,
    Paragraph,
    Picture,
    Quote,
    Rule,
    Span,
    Spans,
    Table,
    walk,
    words,
)

type Visual = Table | ChartBlock | Picture

SPEAKER_NOTES = re.compile(r"\s*(?:speaker )?notes\s*:\s*", re.IGNORECASE)
_TABLE_SIZES = (16, 14, 12, 11)
_SPLIT_TABLE = 12
_SHARES = (0.5, 0.6, 0.7, 0.8, 0.9)
_TABLE_LINE = 1.2  # height, in letter sizes
_INDENT = 0.35  # inches for each level of a list


@dataclass(frozen=True)
class Setting:
    """How words are set, which decides how much room they need. The rest is in letter sizes."""

    sizes: Sequence[int] = (22, 20, 18, 16, 14)
    letter: float = 0.5  # average width, on the safe side for Calibri
    line: float = 1.2  # height
    gap: float = 0.45  # space after a paragraph

    @property
    def split(self) -> int:
        """When one slide is not enough anyway, stay readable."""
        return min(18, self.sizes[0])


class LineKind(Enum):
    PLAIN = auto()
    BULLET = auto()
    NUMBER = auto()
    HEADING = auto()
    QUOTE = auto()
    CODE = auto()


@dataclass(frozen=True)
class Line:
    """A paragraph of a slide."""

    kind: LineKind
    spans: Spans
    level: int = 0
    number: int = 1


@dataclass(frozen=True)
class SlidePlan:
    title: Spans
    lines: list[Line] = field(default_factory=list)
    visuals: list[Visual] = field(default_factory=list)
    notes: list[Block] = field(default_factory=list)  # what the speaker says
    is_opening: bool = False
    text_size: int = 0  # points; 0 leaves it to the layout
    table_size: int = _TABLE_SIZES[0]


@dataclass(frozen=True)
class Room:
    """The place for text on a slide, in inches."""

    width: float
    height: float


@dataclass(frozen=True)
class Rooms:
    whole: Room
    half: Room  # for text that shares its slide with a chart, table or picture
    visual_width: float  # for what stands beside that text
    setting: Setting = field(default_factory=Setting)


def plan_slides(blocks: Sequence[Block], rooms: Rooms) -> list[SlidePlan]:
    planned: list[SlidePlan] = []
    for number, part in enumerate(_parts(blocks)):
        plan = _plan(part, opening=number == 0)
        planned += _fitted(plan, rooms)
    return planned


def _parts(blocks: Sequence[Block]) -> Iterator[list[Block]]:
    """One list for each slide. Without any `---`, each heading starts a slide."""
    ruled = any(isinstance(block, Rule) for block in blocks)
    part: list[Block] = []
    for block in blocks:
        starts = isinstance(block, Rule) if ruled else isinstance(block, Heading)
        if starts and part:
            yield part
            part = []
        if not isinstance(block, Rule):
            part.append(block)
    if part:
        yield part


def _plan(part: list[Block], *, opening: bool) -> SlidePlan:
    shown, notes = _without_notes(part)
    title: Spans = []
    if shown and isinstance(shown[0], Heading):
        title = shown[0].spans
        is_opening = opening and shown[0].level == 1
        shown = shown[1:]
    else:
        is_opening = False
    visuals = [block for block in walk(shown) if isinstance(block, Table | ChartBlock | Picture)]
    lines = [line for block in shown for line in _lines(block)]
    return SlidePlan(title, lines, visuals, notes, is_opening and not visuals)


def _without_notes(part: list[Block]) -> tuple[list[Block], list[Block]]:
    """What stands after a line "Notes:" is for the speaker only."""
    for index, block in enumerate(part):
        if not isinstance(block, Paragraph | Heading):
            continue
        # The line may end the paragraph above it when the writer left out the empty line.
        for position, span in enumerate(block.spans):
            starts_line = position == 0 or block.spans[position - 1].line_break
            opening = SPEAKER_NOTES.match(span.text) if starts_line else None
            if opening:
                rest = [
                    replace(span, text=span.text[opening.end() :]),
                    *block.spans[position + 1 :],
                ]
                before = [Paragraph(block.spans[:position])] if position else []
                after = [Paragraph(rest)] if words(rest).strip() else []
                return [*part[:index], *before], [*after, *part[index + 1 :]]
    return part, []


def _lines(block: Block, level: int = 0) -> Iterator[Line]:
    match block:
        case Heading():
            yield Line(LineKind.HEADING, block.spans)
        case Paragraph():
            yield Line(LineKind.PLAIN, block.spans, level)
        case Code():
            yield Line(LineKind.CODE, _code(block.text))
        case Quote():
            for inner in block.blocks:
                for line in _lines(inner, level):
                    plain = line.kind is LineKind.PLAIN
                    yield replace(line, kind=LineKind.QUOTE) if plain else line
        case ListBlock():
            kind = LineKind.NUMBER if block.ordered else LineKind.BULLET
            for index, item in enumerate(block.items):
                for position, inner in enumerate(item):
                    if position == 0 and isinstance(inner, Paragraph):
                        yield Line(kind, inner.spans, level, block.start + index)
                    else:
                        yield from _lines(inner, min(level + 1, 3))


def _code(text: str) -> Spans:
    spans: Spans = []
    for line in text.split("\n"):
        spans += [Span(line, code=True), Span(line_break=True)]
    return spans[:-1]


def _fitted(plan: SlidePlan, rooms: Rooms) -> list[SlidePlan]:
    """One slide, or several with the same title when the text cannot be made small enough."""
    if plan.is_opening:
        return [plan]
    setting = rooms.setting
    first = rooms.half if plan.visuals and plan.lines else rooms.whole
    if size := fitting(plan.lines, first, setting):
        slides = [replace(plan, text_size=size)]
    else:
        # The chart stays with the first part of the text; what the speaker says too.
        rest = replace(plan, visuals=[], notes=[])
        slides = [
            replace(rest if number else plan, lines=lines, text_size=setting.split)
            for number, lines in enumerate(_split_lines(plan.lines, first, rooms))
        ]
    return [each for slide in slides for each in _with_tables_split(slide, rooms)]


def fitting(lines: Sequence[Line], room: Room, setting: Setting) -> int | None:
    """The largest size at which these paragraphs have room."""
    sizes = (s for s in setting.sizes if height(lines, s, room.width, setting) <= room.height)
    return next(sizes, None)


def _split_lines(lines: list[Line], first: Room, rooms: Rooms) -> list[list[Line]]:
    def filled(share: float) -> list[list[Line]]:
        pieces, left, place = [], lines, first
        while left:
            limited = replace(place, height=place.height * share)
            count = _that_fit(left, limited, rooms.setting)
            pieces.append(left[:count])
            left, place = left[count:], rooms.whole
        return pieces

    return _evenly(filled)


def _evenly[T](filled: Callable[[float], list[T]]) -> list[T]:
    """As few slides as possible, none of them almost empty. `filled` uses a share of each."""
    fewest = filled(1.0)
    for share in _SHARES:
        pieces = filled(share)
        if len(pieces) == len(fewest):
            return pieces
    return fewest


def _that_fit(lines: list[Line], room: Room, setting: Setting) -> int:
    def needed(count: int) -> float:
        return height(lines[:count], setting.split, room.width, setting)

    count = 1
    while count < len(lines) and needed(count + 1) <= room.height:
        count += 1
    # A heading at the bottom belongs to what follows.
    return count - 1 if count > 1 and lines[count - 1].kind is LineKind.HEADING else count


def height(lines: Sequence[Line], size: int, width: float, setting: Setting) -> float:
    """Inches these paragraphs need, estimated from the number of letters."""
    total = 0.0
    for line in lines:
        room = width - _INDENT * (line.level + (line.kind in (LineKind.BULLET, LineKind.NUMBER)))
        letter = size * (0.62 if line.kind is LineKind.CODE else setting.letter) / 72
        rows = sum(
            max(1, math.ceil(len(part) * letter / room)) for part in words(line.spans).split("\n")
        )
        total += (rows * setting.line + setting.gap) * size / 72
    return total


def _with_tables_split(plan: SlidePlan, rooms: Rooms) -> list[SlidePlan]:
    """A table with more rows than a slide can hold goes on, with its header, on the next."""
    if len(plan.visuals) != 1 or not isinstance(table := plan.visuals[0], Table):
        return [plan]
    room, setting = rooms.whole, rooms.setting
    available = room.height
    if stacked(plan):
        available -= height(plan.lines, plan.text_size, room.width, setting) + 0.15
    width = room.width if stacked(plan) or not plan.lines else rooms.visual_width
    heights = {size: row_heights(table, size, width, setting) for size in _TABLE_SIZES}
    for size in _TABLE_SIZES:
        if sum(heights[size]) <= available:
            return [replace(plan, table_size=size)]
    head, *body = heights[_SPLIT_TABLE]

    def filled(share: float) -> list[list[int]]:
        pieces: list[list[int]] = [[]]
        used, limit = head, available * share
        for index, row in enumerate(body, start=1):
            if pieces[-1] and used + row > limit:
                pieces.append([])
                used, limit = head, room.height * share
            pieces[-1].append(index)
            used += row
        return pieces

    slides = []
    for number, piece in enumerate(_evenly(filled)):
        part = replace(table, rows=[table.rows[0], *(table.rows[index] for index in piece)])
        kept = {} if number == 0 else {"lines": [], "notes": []}
        slides.append(replace(plan, visuals=[part], table_size=_SPLIT_TABLE, **kept))
    return slides


def stacked(plan: SlidePlan) -> bool:
    """Wide tables and several visuals need the whole width, with the text above them."""
    if not plan.lines or not plan.visuals:
        return False
    first = plan.visuals[0]
    return len(plan.visuals) > 1 or (isinstance(first, Table) and len(first.rows[0]) > 4)


def table_columns(table: Table, width: float) -> list[float]:
    columns = len(table.rows[0])
    amounts = [6.0] * columns
    for row in table.rows:
        for column, cell in enumerate(row[:columns]):
            text = words(cell)
            longest = max((len(word) for word in text.split()), default=0)
            amounts[column] = max(amounts[column], longest * 1.3, min(len(text), 48) ** 0.85)
    return [width * amount / sum(amounts) for amount in amounts]


def row_heights(table: Table, size: int, width: float, setting: Setting) -> list[float]:
    columns = table_columns(table, width)
    letter = size * setting.letter / 72
    return [
        max(
            math.ceil(max(1, len(words(cell))) * letter / max(0.3, column - 0.2))
            for cell, column in zip(row, columns, strict=False)
        )
        * size
        * _TABLE_LINE
        / 72
        + size * 0.75 / 72
        for row in table.rows
    ]
