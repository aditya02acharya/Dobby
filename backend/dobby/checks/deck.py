"""A slide deck as boxes on slides."""

import io
from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from lxml import etree  # ty: ignore[missing-module-member] (it is compiled)
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER
from pptx.oxml.ns import qn

from dobby.sources.extraction.slides import open_slides

_POINT = 12_700  # EMU
_USUAL_SIZE = 18.0  # points, when the file leaves it to the theme
_SMALL_PRINT = {PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.DATE, PP_PLACEHOLDER.SLIDE_NUMBER}


class BoxKind(StrEnum):
    TEXT = "text"
    PICTURE = "picture"
    CHART = "chart"
    TABLE = "table"


@dataclass(frozen=True)
class Box:
    """Something the audience sees. Sizes are shares of the slide, so 1.0 is its far edge."""

    kind: BoxKind
    name: str
    left: float
    top: float
    right: float
    bottom: float  # where its content ends, which can be below the frame
    text: str = ""
    smallest_size: float | None = None  # points, where the file says so
    is_title: bool = False
    is_small_print: bool = False
    in_layout_colour: bool = False  # it stands in a place of the layout, which gives the colour
    inks: frozenset[str] = frozenset()  # the colours that its words name themselves

    @property
    def label(self) -> str:
        return f"“{self.text[:40]}”" if self.text else f"the {self.kind} {self.name}"

    @property
    def area(self) -> float:
        return max(self.right - self.left, 0) * max(self.bottom - self.top, 0)

    def shared_area(self, other: Box) -> float:
        width = min(self.right, other.right) - max(self.left, other.left)
        height = min(self.bottom, other.bottom) - max(self.top, other.top)
        return max(width, 0) * max(height, 0)


@dataclass(frozen=True)
class ChartLook:
    title: str
    categories: list[str]
    series: list[str]
    has_legend: bool


@dataclass(frozen=True)
class Slide:
    number: int
    boxes: list[Box]
    charts: list[ChartLook]
    notes: str
    ground: bytes  # its own background and the name of its layout: what the words stand on

    @property
    def words(self) -> int:
        return sum(len(box.text.split()) for box in self.boxes)


def read_deck(data: bytes) -> list[Slide]:
    """Slow for large decks: run it in a thread."""
    deck = open_slides(io.BytesIO(data)).presentation
    size = (deck.slide_width or 1, deck.slide_height or 1)
    return [_slide(number, slide, size) for number, slide in enumerate(deck.slides, start=1)]


def _slide(number: int, slide: Any, size: tuple[int, int]) -> Slide:
    title = slide.shapes.title
    shapes = list(_flat(slide.shapes))
    boxes = [
        box
        for shape in shapes
        if (
            box := _box(
                shape, size, is_title=title is not None and shape.shape_id == title.shape_id
            )
        )
    ]
    notes = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
    charts = [_chart(shape.chart) for shape in shapes if getattr(shape, "has_chart", False)]
    own = slide._element.find(f"{qn('p:cSld')}/{qn('p:bg')}")  # noqa: SLF001
    ground = slide.slide_layout.name.encode() + (b"" if own is None else etree.tostring(own))
    return Slide(number, boxes, charts, notes.text.strip() if notes else "", ground)


def _flat(shapes: Any) -> Iterator[Any]:
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _flat(shape.shapes)
        else:
            yield shape


def _box(shape: Any, size: tuple[int, int], *, is_title: bool) -> Box | None:
    kind, text, smallest = _content(shape)
    if kind is None or shape.left is None or shape.width is None:
        return None
    width, height = size
    bottom = shape.top + max(shape.height, _text_height(shape) if kind == BoxKind.TEXT else 0)
    inks = _inks(shape) if kind == BoxKind.TEXT else frozenset[str]()
    small_print = shape.is_placeholder and shape.placeholder_format.type in _SMALL_PRINT
    return Box(
        kind,
        shape.name,
        shape.left / width,
        shape.top / height,
        (shape.left + shape.width) / width,
        bottom / height,
        text,
        smallest,
        is_title,
        small_print,
        in_layout_colour=kind == BoxKind.TEXT and shape.is_placeholder and not inks,
        inks=inks,
    )


def _inks(shape: Any) -> frozenset[str]:
    fills = f".//{qn('a:rPr')}/{qn('a:solidFill')}/*"
    return frozenset(
        f"{fill.tag} {sorted(fill.attrib.items())}"
        for fill in shape._element.iterfind(fills)  # noqa: SLF001
    )


def _content(shape: Any) -> tuple[BoxKind | None, str, float | None]:
    if getattr(shape, "has_chart", False):
        return BoxKind.CHART, "", None
    if getattr(shape, "has_table", False):
        cells = [cell for row in shape.table.rows for cell in row.cells]
        sizes = [size for cell in cells for size in _sizes(cell.text_frame)]
        words = " ".join(cell.text_frame.text for cell in cells)
        return BoxKind.TABLE, words, min(sizes, default=None)
    if shape.shape_type == MSO_SHAPE_TYPE.PICTURE or hasattr(shape, "image"):
        return BoxKind.PICTURE, "", None
    if shape.has_text_frame and shape.text_frame.text.strip():
        words = " ".join(shape.text_frame.text.split())
        return BoxKind.TEXT, words, min(_sizes(shape.text_frame), default=None)
    return None, "", None


def _sizes(frame: Any) -> list[float]:
    return [
        size.pt
        for paragraph in frame.paragraphs
        for run in paragraph.runs
        if run.text.strip() and (size := run.font.size or paragraph.font.size) is not None
    ]


def _text_height(shape: Any) -> int:
    """About how tall the words are once they are set in this width, in EMU."""
    frame = shape.text_frame
    if frame.word_wrap is False or frame._txBody.bodyPr.normAutofit is not None:  # noqa: SLF001
        return 0  # it does not wrap, or it shrinks to fit
    inner = max(shape.width - (frame.margin_left or 0) - (frame.margin_right or 0), _POINT)
    points = 0.0
    for paragraph in frame.paragraphs:
        size = next(iter(_paragraph_sizes(paragraph)), _USUAL_SIZE)
        per_line = max(inner / _POINT / (size * 0.48), 1)  # letters are about half as wide as high
        points += max(-(-len(paragraph.text) // per_line), 1) * size * 1.2
    # A generous margin, because this is an estimate and a false alarm costs a repair.
    return int(points * 0.85 * _POINT)


def _paragraph_sizes(paragraph: Any) -> Iterator[float]:
    for run in paragraph.runs:
        if size := run.font.size or paragraph.font.size:
            yield size.pt


def _chart(chart: Any) -> ChartLook:
    plots = list(chart.plots)
    title = (
        chart.chart_title.text_frame.text
        if chart.has_title and chart.chart_title.has_text_frame
        else ""
    )
    return ChartLook(
        title=title,
        categories=[str(each) for each in plots[0].categories] if plots else [],
        series=[str(series.name or "") for plot in plots for series in plot.series],
        has_legend=chart.has_legend,
    )
