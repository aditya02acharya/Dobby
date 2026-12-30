"""Puts charts, tables and pictures on a slide, beside or below its text."""

import io
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

from lxml import etree  # ty: ignore[missing-module-member] (it is compiled)
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from . import deck_template as template
from . import look
from .deck_plan import SlidePlan, Visual, height, row_heights, stacked, table_columns
from .deck_template import Box
from .deck_words import SlideWords
from .office_charts import chart_data, chart_type, dress
from .pictures import measure
from .tree import (
    ChartBlock,
    Picture,
    Span,
    Spans,
    Table,
    claims_in,
    words,
)
from .word import describe_chart

_SIDES = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}


class Visuals:
    """What one slide shows besides its text."""

    def __init__(self, slide: Any, words: SlideWords, pictures: Mapping[str, bytes]) -> None:
        self._slide = slide
        self._words = words
        self._pictures = pictures

    def place(self, plan: SlidePlan) -> None:
        spare = next((s for s in self._slide.placeholders if s.placeholder_format.idx == 2), None)
        if spare is not None:
            spare._element.getparent().remove(spare._element)  # noqa: SLF001
        if not plan.visuals:
            return
        left, top, width, tall = (
            template.LEFT,
            template.BODY_TOP,
            template.INNER,
            template.BODY_HEIGHT,
        )
        if stacked(plan):
            taken = height(plan.lines, plan.text_size, template.INNER) + 0.15
            top, tall = top + taken, tall - taken
        elif plan.lines:
            left, top, width, tall = template.visual_beside()
        gap = 0.4
        each = (width - gap * (len(plan.visuals) - 1)) / len(plan.visuals)
        for index, visual in enumerate(plan.visuals):
            self._visual(visual, (left + index * (each + gap), top, each, tall), plan)

    def _visual(self, visual: Visual, box: Box, plan: SlidePlan) -> None:
        match visual:
            case ChartBlock():
                self._chart(visual, box, plan)
            case Table():
                self._table(visual, box, plan.table_size)
            case Picture():
                self._picture(visual, box)

    def _chart(self, block: ChartBlock, box: Box, plan: SlidePlan) -> None:
        chart = block.chart
        left, top, width, tall = box
        unit = chart.unit if chart.unit != "%" else ""
        same_title = chart.title.casefold() == words(plan.title).strip().casefold()
        caption = [Span(chart.title, bold=True)] if chart.title and not same_title else []
        if unit:
            caption.append(Span(f"  {unit}" if caption else unit.capitalize()))
        if caption:
            self._words.box(self._slide, (left, top, width, 0.35), caption, 14)
            top, tall = top + 0.4, tall - 0.4
        if block.source:
            self._words.box(
                self._slide, (left, top + tall - 0.28, width, 0.28), _sourced(block.source), 11
            )
            tall -= 0.36
        frame = self._slide.shapes.add_chart(
            chart_type(chart),
            *(Inches(side) for side in (left, top, width, tall)),
            chart_data(chart),
        )
        dress(frame.chart, chart, points=14)
        _describe(frame, describe_chart(block))

    def _table(self, block: Table, box: Box, size: int) -> None:
        left, top, width, tall = box
        columns = table_columns(block, width)
        heights = row_heights(block, size, width)
        # Few rows spread out a little, but never over the whole slide.
        spread = min(1.35, max(1.0, tall * 0.8 / sum(heights)))
        frame = self._slide.shapes.add_table(
            len(block.rows), len(columns), *(Inches(side) for side in (left, top, width, 1))
        )
        table = frame.table
        _plain_style(table)
        for column, wide in zip(table.columns, columns, strict=True):
            column.width = Inches(wide)
        for index, row in enumerate(block.rows):
            table.rows[index].height = Inches(heights[index] * spread)
            for column in range(len(columns)):
                cell = table.cell(index, column)
                spans = row[column] if column < len(row) else []
                if index == 0:
                    spans = [replace(span, bold=True) for span in spans]
                self._words.write(cell.text_frame.paragraphs[0], spans, size)
                side = block.align[column] if column < len(block.align) else "left"
                cell.text_frame.paragraphs[0].alignment = _SIDES.get(side, PP_ALIGN.LEFT)
                _dress_cell(cell, head=index == 0, last=index == len(block.rows) - 1)
        if block.source:
            bottom = top + sum(heights) * spread + 0.08
            self._words.box(self._slide, (left, bottom, width, 0.28), _sourced(block.source), 11)

    def _picture(self, block: Picture, box: Box) -> None:
        data = self._pictures.get(block.name)
        picture = measure(data) if data else None
        left, top, width, tall = box
        if picture is None:
            self._words.box(
                self._slide, box, [Span("Picture: "), *(block.caption or [Span(block.name)])], 14
            )
            return
        cited = bool(claims_in(block.caption))  # otherwise the slide itself says what it shows
        tall -= 0.36 if cited else 0
        # A picture on a slide fills the place it has; on paper it keeps its natural size.
        scale = min(Inches(width) / picture.width, Inches(tall) / picture.height)
        across, down = int(picture.width * scale), int(picture.height * scale)
        side = Inches(left) + (Inches(width) - across) // 2
        shape = self._slide.shapes.add_picture(
            io.BytesIO(picture.data), side, Inches(top), across, down
        )
        if cited:
            below = (side / Inches(1), top + down / Inches(1) + 0.08, across / Inches(1), 0.28)
            self._words.box(self._slide, below, block.caption, 11)
        _describe(shape, block.description)


def _sourced(spans: Spans) -> Spans:
    if words(spans).lstrip().lower().startswith("source"):
        return spans
    return [Span("Source: "), *spans]


def _describe(shape: Any, text: str) -> None:
    shape._element.find(f".//{qn('p:cNvPr')}").set("descr", text)  # noqa: SLF001


def _plain_style(table: Any) -> None:
    """Without the blue bands of Office's usual table style."""
    table.horz_banding = False
    table.first_row = True
    style = table._tbl.tblPr.find(qn("a:tableStyleId"))  # noqa: SLF001
    style.text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"  # "No Style, No Grid"


def _dress_cell(cell: Any, *, head: bool, last: bool) -> None:
    cell.margin_left = cell.margin_right = Inches(0.14)
    cell.margin_top = cell.margin_bottom = Inches(0.04)
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    properties = cell._tc.get_or_add_tcPr()  # noqa: SLF001
    strong = head or last
    lines: Sequence[str] = ("a:lnT", "a:lnB") if head else ("a:lnB",)
    for position, name in enumerate(lines):
        line = etree.Element(qn(name), w=str(Pt(1.25 if strong else 0.5)))
        fill = etree.SubElement(line, qn("a:solidFill"))
        colour = look.INK if strong else look.RULE
        etree.SubElement(fill, qn("a:srgbClr")).set("val", str(RGBColor.from_string(colour)))
        properties.insert(position, line)
