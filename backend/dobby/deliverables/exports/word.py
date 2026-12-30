"""Writes Word documents: real headings, lists, tables, charts and endnotes."""

import io
from collections.abc import Sequence
from dataclasses import replace

import docx
from docx.document import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_TAB_ALIGNMENT
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml.ns import qn
from docx.section import Section
from docx.shared import Cm, Emu, Pt
from docx.table import Table as WordTable
from docx.table import _Cell
from docx.text.paragraph import Paragraph as WordParagraph

from dobby.deliverables.charts import Chart, ChartType

from . import look
from .manuscript import Manuscript
from .office_charts import chart_files
from .pictures import measure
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
    words,
)
from .word_parts import Endnotes, add_chart, element, field, link, run
from .word_styles import dress

NOTES_HEADING = "Notes and sources"
_LIST_STYLES = {True: "List Number", False: "List Bullet"}
_SIDES = {
    "left": WD_ALIGN_PARAGRAPH.LEFT,
    "center": WD_ALIGN_PARAGRAPH.CENTER,
    "right": WD_ALIGN_PARAGRAPH.RIGHT,
}


def write_word(manuscript: Manuscript) -> bytes:
    return _Writer(manuscript).write()


class _Writer:
    def __init__(self, manuscript: Manuscript) -> None:
        self._manuscript = manuscript
        pattern = manuscript.pattern if manuscript.pattern and manuscript.pattern.is_word else None
        self._document: Document = docx.Document(io.BytesIO(pattern.base) if pattern else None)
        self._endnotes = Endnotes(self._document)
        dressed = dress(self._document, pattern.look if pattern else None)
        self._palette, self._width = dressed.palette, dressed.width
        self._is_given = pattern is not None

    def write(self) -> bytes:
        document, manuscript = self._document, self._manuscript
        core = document.core_properties
        core.title, core.author, core.comments = manuscript.title, "Dobby", ""
        core.created = core.modified = manuscript.written_at.replace(tzinfo=None)
        if manuscript.label:
            core.subject = manuscript.label.short
        self._header_and_footer()
        if manuscript.label:
            for line in manuscript.label.lines:
                document.add_paragraph(line, style="Status Label")
            document.add_paragraph().paragraph_format.space_after = Pt(6)
        self._blocks(manuscript.blocks, title_first=True)
        if notes := manuscript.notes.used:
            document.add_heading(NOTES_HEADING, 1)
            self._endnotes.finish(notes)
        written = io.BytesIO()
        document.save(written)
        return written.getvalue()

    def _header_and_footer(self) -> None:
        section = self._document.sections[0]
        if self._is_given:
            self._label_headers(section)
            if any(each.reltype == RT.FOOTER for each in self._document.part.rels.values()):
                return  # it says what the company wants it to say
        elif self._manuscript.label:
            section.header.paragraphs[0].text = f"{self._manuscript.label.short}, not complete"
        footer = section.footer.paragraphs[0]
        stops = footer.paragraph_format.tab_stops
        for old in list(self._document.styles["Footer"].element.iter(qn("w:tabs"))):
            old.getparent().remove(old)
        stops.add_tab_stop(self._width, WD_TAB_ALIGNMENT.RIGHT)
        footer.add_run(f"{self._manuscript.title}\tPage ")
        field(footer, "PAGE", "1")
        footer._p.append(run(" of "))  # noqa: SLF001
        field(footer, "NUMPAGES", "1")

    def _label_headers(self, section: Section) -> None:
        """Above what the template has there, on every kind of page that it knows."""
        label = self._manuscript.label
        if label is None:
            return
        headers = [section.header]
        if section.different_first_page_header_footer:
            headers.append(section.first_page_header)
        if self._document.settings.odd_and_even_pages_header_footer:
            headers.append(section.even_page_header)
        for header in headers:
            first = header.paragraphs[0] if header.paragraphs else header.add_paragraph()
            lead = first.insert_paragraph_before(style="Header")
            lead.add_run(f"{label.short}, not complete").bold = True

    def _blocks(
        self, blocks: Sequence[Block], *, title_first: bool = False, depth: int = 0
    ) -> None:
        for index, block in enumerate(blocks):
            match block:
                case Heading(level=1) if title_first and index == 0:
                    self._spans(self._document.add_paragraph(style="Title"), block.spans)
                case Heading():
                    level = min(block.level - self._manuscript.heading_shift, 4)
                    self._spans(self._document.add_heading("", max(1, level)), block.spans)
                case Paragraph():
                    self._spans(self._document.add_paragraph(), block.spans)
                case ListBlock():
                    self._list(block, depth)
                case Quote():
                    self._quote(block)
                case Code():
                    self._code(block)
                case Table():
                    self._table(block)
                case ChartBlock():
                    self._chart(block)
                case Picture():
                    self._picture(block)
                case Rule():
                    self._rule()

    # --- Words ---------------------------------------------------------------------------

    def _spans(self, paragraph: WordParagraph, spans: Spans) -> None:
        previous: Span | None = None
        for span in spans:
            if span.claim is not None:
                if previous and previous.claim is not None:
                    paragraph._p.append(run(",", "EndnoteReference"))  # noqa: SLF001
                self._endnotes.refer(paragraph, self._manuscript.notes.number(span.claim))
            elif span.line_break:
                paragraph.add_run().add_break(WD_BREAK.LINE)
            else:
                self._words(paragraph, span)
            previous = span

    def _words(self, paragraph: WordParagraph, span: Span) -> None:
        made = paragraph.add_run(span.text)
        made.bold, made.italic = span.bold or None, span.italic or None
        made.font.strike = span.strike or None
        if span.code:
            made.font.name, made.font.size = look.CODE_FONT, Pt(9.5)
        if span.url:
            made.style = "Hyperlink"
            paragraph._p.append(link(self._document.part, span.url, [made._r]))  # noqa: SLF001

    # --- Blocks ----------------------------------------------------------------------------

    def _list(self, block: ListBlock, depth: int) -> None:
        style = _LIST_STYLES[block.ordered] + ("", " 2", " 3")[min(depth, 2)]
        numbering = self._new_numbering(style, block.start) if block.ordered else None
        for item in block.items:
            for index, part in enumerate(item):
                if isinstance(part, Paragraph) and index == 0:
                    paragraph = self._document.add_paragraph(style=style)
                    if numbering is not None:
                        paragraph._p.get_or_add_pPr().append(numbering_of(numbering))  # noqa: SLF001
                    self._spans(paragraph, part.spans)
                elif isinstance(part, Paragraph):
                    paragraph = self._document.add_paragraph(
                        style=f"List Continue{('', ' 2', ' 3')[min(depth, 2)]}"
                    )
                    self._spans(paragraph, part.spans)
                else:
                    self._blocks([part], depth=depth + 1)
        if not depth:
            self._document.paragraphs[-1].paragraph_format.space_after = Pt(8)

    def _new_numbering(self, style: str, start: int) -> int:
        """Word goes on counting through every list of a style unless each list has its own."""
        numbering = self._document.part.numbering_part.element
        used = self._document.styles[style].element.find(f".//{qn('w:numId')}").get(qn("w:val"))
        original = next(n for n in numbering.num_lst if str(n.numId) == used)
        number = numbering.add_num(original.abstractNumId.val)
        number.add_lvlOverride(ilvl=0).add_startOverride(start)
        return number.numId

    def _quote(self, block: Quote) -> None:
        for part in block.blocks:
            if isinstance(part, Paragraph):
                self._spans(self._document.add_paragraph(style="Quote"), part.spans)
            else:
                self._blocks([part])

    def _code(self, block: Code) -> None:
        paragraph = self._document.add_paragraph(style="Code Block")
        for index, line in enumerate(block.text.split("\n")):
            if index:
                paragraph.add_run().add_break(WD_BREAK.LINE)
            paragraph.add_run(line)

    def _rule(self) -> None:
        paragraph = self._document.add_paragraph()
        borders = element("w:pBdr")
        borders.append(
            element("w:bottom", w_val="single", w_sz=4, w_space=1, w_color=self._palette.rule)
        )
        paragraph._p.get_or_add_pPr().append(borders)  # noqa: SLF001

    def _table(self, block: Table) -> None:
        columns = max(len(row) for row in block.rows)
        table = self._document.add_table(0, columns)
        table.alignment = WD_TABLE_ALIGNMENT.LEFT
        widths = column_widths(block.rows, columns, self._width)
        for index, spans in enumerate(block.rows):
            row = table.add_row()
            properties = row._tr.get_or_add_trPr()  # noqa: SLF001
            properties.append(element("w:cantSplit"))
            if index == 0:
                properties.append(element("w:tblHeader"))
            last = index == len(block.rows) - 1
            for column, cell in enumerate(row.cells):
                cell.width = widths[column]
                content = spans[column] if column < len(spans) else []
                side = block.align[column] if column < len(block.align) else "left"
                self._cell(cell, content, side, head=index == 0, last=last)
                # Keep the table in one piece where a page allows it, always with its first rows.
                cell.paragraphs[0].paragraph_format.keep_with_next = not last and (
                    index < 2 or len(block.rows) <= 12
                )
        _fix_widths(table, widths)
        self._source_line(block.source)

    def _cell(self, cell: _Cell, spans: Spans, side: str, *, head: bool, last: bool) -> None:
        paragraph = cell.paragraphs[0]
        paragraph.style = "Table Text"
        paragraph.alignment = _SIDES.get(side, WD_ALIGN_PARAGRAPH.LEFT)
        self._spans(paragraph, [_bold(span) for span in spans] if head else spans)
        weight, colour = (8, self._palette.ink) if head or last else (4, self._palette.rule)
        borders = element("w:tcBorders")
        if head:
            borders.append(
                element("w:top", w_val="single", w_sz=8, w_space=0, w_color=self._palette.ink)
            )
        borders.append(element("w:bottom", w_val="single", w_sz=weight, w_space=0, w_color=colour))
        cell._tc.get_or_add_tcPr().append(borders)  # noqa: SLF001

    def _chart(self, block: ChartBlock) -> None:
        chart = block.chart
        title = self._document.add_paragraph(chart.title, style="Caption")
        if chart.unit and chart.unit != "%":
            unit = title.add_run(f"  {chart.unit}")
            unit.bold = False
        if self._is_given:  # its style may leave the title behind on the page before
            title.paragraph_format.keep_with_next = True
        height = _chart_height(chart)
        paragraph = self._document.add_paragraph()
        paragraph.paragraph_format.space_after = Pt(2)
        paragraph.paragraph_format.keep_with_next = bool(block.source)
        files = chart_files(chart, self._width, height, self._palette)
        add_chart(paragraph, self._document, files, self._width, height, describe_chart(block))
        self._source_line(block.source)

    def _picture(self, block: Picture) -> None:
        data = self._manuscript.pictures.get(block.name)
        size = measure(data) if data else None
        if data is None or size is None:
            paragraph = self._document.add_paragraph("Picture: ")
            self._spans(paragraph, block.caption or [Span(block.name)])
            return
        paragraph = self._document.add_paragraph()
        paragraph.paragraph_format.keep_with_next = bool(block.caption)
        width, height = size.fit(self._width, Cm(17))
        shape = paragraph.add_run().add_picture(io.BytesIO(size.data), width, height)
        shape._inline.docPr.set("descr", block.description)  # noqa: SLF001
        if block.caption:
            self._spans(self._document.add_paragraph(style="Source Line"), block.caption)

    def _source_line(self, spans: Spans) -> None:
        paragraph = self._document.add_paragraph(style="Source Line")
        if spans:
            if not words(spans).lstrip().lower().startswith("source"):
                paragraph.add_run("Source: " if words(spans).strip() else "Source")
            self._spans(paragraph, spans)


def _chart_height(chart: Chart) -> int:
    if chart.type is not ChartType.BAR:
        return Cm(7.2)
    rows = len(chart.categories) * (1 + 0.35 * (len(chart.series) - 1))
    return Cm(min(12, 2.2 + 0.85 * rows))


def describe_chart(block: ChartBlock) -> str:
    """For people who cannot see the chart: what it shows, with every value."""
    chart = block.chart
    rows = "; ".join(", ".join(row) for row in chart.rows[1:])
    return f"{chart.type.capitalize()} chart. {chart.title}. {', '.join(chart.rows[0])}: {rows}."


def _bold(span: Span) -> Span:
    return replace(span, bold=True) if span.text else span


def numbering_of(number: int) -> object:
    properties = element("w:numPr")
    properties.extend([element("w:ilvl", w_val=0), element("w:numId", w_val=number)])
    return properties


def column_widths(rows: Sequence[Sequence[Spans]], columns: int, total: int) -> list[Emu]:
    """Wide enough for the longest word and otherwise in proportion to the text."""
    longest_word = [4] * columns
    amount = [4.0] * columns
    for row in rows:
        for column, spans in enumerate(row[:columns]):
            text = words(spans)
            longest_word[column] = max(longest_word[column], *(len(w) for w in text.split()), 0)
            amount[column] = max(amount[column], min(len(text), 60))
    shares = [
        max(word * 1.15, length**0.75 * 2)
        for word, length in zip(longest_word, amount, strict=True)
    ]
    return [Emu(int(total * share / sum(shares))) for share in shares]


def _fix_widths(table: WordTable, widths: Sequence[Emu]) -> None:
    table.autofit = False
    grid = table._tbl.tblGrid  # noqa: SLF001
    for column, width in zip(grid.gridCol_lst, widths, strict=True):
        column.w = Emu(width)
