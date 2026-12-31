"""PowerPoint presentations and templates: text, tables, chart data and speaker notes."""

from collections.abc import Iterable, Iterator
from typing import BinaryIO

from lxml import etree  # ty: ignore[missing-module-member] (it is compiled)
from pptx.chart.chart import Chart
from pptx.opc.package import PartFactory
from pptx.oxml.ns import qn
from pptx.package import Package
from pptx.parts.presentation import PresentationPart
from pptx.presentation import Presentation
from pptx.shapes.base import BaseShape
from pptx.shapes.graphfrm import GraphicFrame
from pptx.shapes.group import GroupShape
from pptx.slide import Slide

from dobby.contract import Receipt

from .dates import stated_date, write_date
from .document import Extracted, lacking
from .kinds import Given
from .words import count, numbered
from .writer import TextFull, Writer, row, tidy

_DIAGRAMS = "http://schemas.openxmlformats.org/drawingml/2006/diagram"
_PRESENTATION = "application/vnd.openxmlformats-officedocument.presentationml"
_ALSO_SLIDES = (
    f"{_PRESENTATION}.slideshow.main+xml",
    f"{_PRESENTATION}.template.main+xml",
    "application/vnd.ms-powerpoint.slideshow.macroEnabled.main+xml",
    "application/vnd.ms-powerpoint.template.macroEnabled.main+xml",
    "application/vnd.ms-powerpoint.presentation.macroEnabled.main+xml",
)
PartFactory.part_type_for |= dict.fromkeys(_ALSO_SLIDES, PresentationPart)


def read_slides(given: Given) -> Extracted:
    with given.open() as file:
        main = open_slides(file)
    deck = main.presentation
    is_template = "template" in main.content_type.lower()
    writer = Writer(given.until)
    without_text: list[int] = []
    notes: list[str] = []
    try:
        for number, slide in enumerate(deck.slides, 1):
            if not _write_slide(writer, slide, number):
                without_text.append(number)
        _write_masters(writer, deck)
    except TextFull:
        notes.append("The presentation is very long, and its end was not read.")
    what = _what(deck, is_template, "macro" in main.content_type.lower())
    if not deck.slides:
        return Extracted(readable=False, receipt=Receipt(what=what), remark="It has no slides.")
    if len(without_text) == len(deck.slides):
        return Extracted.unreadable(
            "The slides have no text.", what=what, unit="slide", total=len(deck.slides)
        )
    if without_text:
        has = "has" if len(without_text) == 1 else "have"
        notes.append(f"{numbered('Slide', without_text)} {has} no text.")
    facts = deck.core_properties
    return Extracted(
        text=writer.text,
        outline=writer.sections,
        title=tidy(facts.title or "").replace("PowerPoint Presentation", ""),
        author=tidy(facts.author or ""),
        published_at=stated_date(writer.text),
        version=f"Last saved {write_date(facts.modified)}" if facts.modified else "",
        receipt=Receipt(what=what, unit="slide", total=len(deck.slides), missing=lacking(*notes)),
    )


def _what(deck: Presentation, is_template: bool, has_macros: bool) -> str:
    slides = len(deck.slides)
    hidden = sum(slide.element.get("show") == "0" for slide in deck.slides)
    layouts = sum(len(master.slide_layouts) for master in deck.slide_masters)
    parts = [
        "PowerPoint template" if is_template else "",
        count(slides, "slide") if slides or not is_template else "",
        f"{hidden} hidden" if hidden else "",
        count(layouts, "layout"),
        "with macros" if has_macros else "",
    ]
    return ", ".join(filter(None, parts))


def open_slides(file: BinaryIO) -> PresentationPart:
    """`pptx.Presentation` turns away slide shows and templates, which are the same inside."""
    main = Package.open(file).main_document_part
    if not isinstance(main, PresentationPart):
        raise TypeError(f"not a presentation but {main.content_type}")
    return main


def _write_slide(writer: Writer, slide: Slide, number: int) -> bool:
    """Returns whether there was anything to write."""
    title_shape = slide.shapes.title
    title = tidy(title_shape.text_frame.text) if title_shape else ""
    writer.section(f"slide {number}: {title}" if title else f"slide {number}")
    writer.paragraph(f"## Slide {number}: {title}" if title else f"## Slide {number}")
    before = writer.length
    others = (s for s in slide.shapes if title_shape is None or s.shape_id != title_shape.shape_id)
    for line in _lines(others):
        writer.line(line)
    if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
        spoken = slide.notes_slide.notes_text_frame.text.strip()
        if spoken:
            writer.line(f"Notes: {spoken}")
    found = bool(title) or writer.length > before
    writer.line("")
    return found


def _write_masters(writer: Writer, deck: Presentation) -> None:
    """What stands on the slides without being part of any, such as a name or "Confidential".
    The placeholders there only say where to click."""
    layouts = {slide.slide_layout.part.partname: slide.slide_layout for slide in deck.slides}
    masters = {each.slide_master.part.partname: each.slide_master for each in layouts.values()}
    lines = dict.fromkeys(
        line
        for each in [*masters.values(), *layouts.values()]
        for line in _lines(shape for shape in each.shapes if not shape.is_placeholder)
    )
    if lines:
        writer.section("master slides")
        writer.paragraph("## On the master slides")
        for line in lines:
            writer.line(line)


def _lines(shapes: Iterable[BaseShape]) -> Iterator[str]:
    for shape in shapes:
        if isinstance(shape, GroupShape):
            yield from _lines(shape.shapes)
        elif isinstance(shape, GraphicFrame) and shape.has_table:
            for table_row in shape.table.rows:
                yield row([tidy(cell.text) for cell in table_row.cells])
        elif isinstance(shape, GraphicFrame) and shape.has_chart:
            yield from _chart(shape.chart)
        elif isinstance(shape, GraphicFrame):
            yield from _diagram(shape)
        elif shape.has_text_frame:
            yield from _paragraphs(shape.element)


def _paragraphs(element: etree._Element) -> Iterator[str]:
    for paragraph in element.iter(qn("a:p")):
        words = (
            " " if piece.tag == qn("a:br") else piece.text or ""
            for piece in paragraph.iter(qn("a:t"), qn("a:br"))
        )
        if text := tidy("".join(words)):
            yield text


def _diagram(frame: GraphicFrame) -> Iterator[str]:
    """The words of SmartArt, which are kept in a file of their own."""
    for relation in frame.element.iter(f"{{{_DIAGRAMS}}}relIds"):
        data = frame.part.related_part(relation.get(qn("r:dm")))
        parser = etree.XMLParser(resolve_entities=False)
        yield from _paragraphs(etree.fromstring(data.blob, parser=parser))


def _chart(chart: Chart) -> Iterator[str]:
    title = tidy(chart.chart_title.text_frame.text) if chart.has_title else ""
    yield f"Chart: {title}" if title else "Chart"
    try:
        for plot in chart.plots:
            yield row(["", *map(str, plot.categories)])
            for series in plot.series:
                values = ["" if value is None else format(value, ".15g") for value in series.values]
                yield row([series.name, *values])
    except AttributeError, KeyError, ValueError:  # kinds of chart the library does not know
        yield "The data of this chart could not be read."
