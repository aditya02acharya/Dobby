"""Parts of a Word file that python-docx does not write: endnotes, links, charts, page numbers."""

from collections.abc import Sequence
from typing import Any

from docx.document import Document
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.packuri import PackURI
from docx.opc.part import Part, XmlPart
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.text.paragraph import Paragraph

from .notes import Note, NotePart
from .office_charts import ChartFiles

_ENDNOTES = "application/vnd.openxmlformats-officedocument.wordprocessingml.endnotes+xml"
_CHART = "application/vnd.openxmlformats-officedocument.drawingml.chart+xml"
_WORKBOOK = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_C = "http://schemas.openxmlformats.org/drawingml/2006/chart"


def element(name: str, text: str | None = None, **attributes: object) -> Any:
    """`element("w:pos", w_val=3)` for `<w:pos w:val="3"/>`."""
    made = OxmlElement(name)
    for key, value in attributes.items():
        prefix, _, local = key.partition("_")
        made.set(qn(f"{prefix}:{local}"), str(value))
    if text is not None:
        made.text = text
        made.set(qn("xml:space"), "preserve")
    return made


def run(text: str, style: str = "", *, italic: bool = False) -> Any:
    made = element("w:r")
    look = element("w:rPr")
    if style:
        look.append(element("w:rStyle", w_val=style))
    if italic:
        look.append(element("w:i"))
    if len(look):
        made.append(look)
    made.append(element("w:t", text))
    return made


def link(part: Part, url: str, runs: Sequence[Any]) -> Any:
    """Words that open an address. `part` is the part of the file that the words are in."""
    made = element("w:hyperlink")
    if url.startswith("#"):
        made.set(qn("w:anchor"), url[1:])
    else:
        made.set(qn("r:id"), part.relate_to(url, RT.HYPERLINK, is_external=True))
    made.extend(runs)
    return made


class Endnotes:
    """Word's own notes: they keep their place and number when somebody edits the document."""

    def __init__(self, document: Document) -> None:
        self._document = document
        self._referred: set[int] = set()

    def refer(self, paragraph: Paragraph, number: int) -> None:
        """Put the number after the words. A second mention refers to the first one's note."""
        if number in self._referred:
            field = element("w:fldSimple", w_instr=f" NOTEREF {_bookmark(number)} \\h ")
            field.append(run(str(number), "EndnoteReference"))
            paragraph._p.append(field)  # noqa: SLF001
            return
        self._referred.add(number)
        made = element("w:r")
        look = element("w:rPr")
        look.append(element("w:rStyle", w_val="EndnoteReference"))
        made.append(look)
        made.append(element("w:endnoteReference", w_id=number))
        # The bookmark is what a second mention points to.
        mark = 1000 + number
        start = element("w:bookmarkStart", w_id=mark, w_name=_bookmark(number))
        paragraph._p.extend([start, made, element("w:bookmarkEnd", w_id=mark)])  # noqa: SLF001

    def finish(self, notes: Sequence[Note]) -> None:
        """Write the notes themselves. Every number referred to must be among them."""
        package = self._document.part.package
        root = parse_xml(f"<w:endnotes {nsdecls('w', 'r')}/>")
        part = XmlPart(PackURI("/word/endnotes.xml"), _ENDNOTES, root, package)
        self._document.part.relate_to(part, RT.ENDNOTES)
        for number, kind in ((-1, "separator"), (0, "continuationSeparator")):
            root.append(_separator(number, kind))
        for note in notes:
            root.append(_endnote(part, note))
        settings = self._document.settings.element
        options = element("w:endnotePr")
        options.append(element("w:numFmt", w_val="decimal"))
        options.extend(element("w:endnote", w_id=number) for number in (-1, 0))
        # The schema wants it before `compat`.
        settings.find(qn("w:compat")).addprevious(options)
        for section in self._document.sections:
            numbers = element("w:endnotePr")
            numbers.append(element("w:numFmt", w_val="decimal"))
            section._sectPr.find(qn("w:pgSz")).addprevious(numbers)  # noqa: SLF001


def _bookmark(number: int) -> str:
    return f"_RefNote{number}"


def _separator(number: int, kind: str) -> Any:
    note = element("w:endnote", w_type=kind, w_id=number)
    paragraph, line = element("w:p"), element("w:r")
    spacing = element("w:pPr")
    spacing.append(element("w:spacing", w_before=0, w_after=0, w_line=240, w_lineRule="auto"))
    line.append(element(f"w:{kind}"))
    paragraph.extend([spacing, line])
    note.append(paragraph)
    return note


def _endnote(part: Part, note: Note) -> Any:
    made = element("w:endnote", w_id=note.number)
    paragraph, look, number = element("w:p"), element("w:pPr"), element("w:r")
    look.append(element("w:pStyle", w_val="EndnoteText"))
    number.append(element("w:endnoteRef"))
    tab = element("w:r")
    tab.append(element("w:tab"))
    paragraph.extend([look, number, tab])
    paragraph.extend(note_words(part, note.parts))
    made.append(paragraph)
    return made


def note_words(part: Part, parts: Sequence[NotePart]) -> list[Any]:
    made = []
    for each in parts:
        if each.url:
            made.append(link(part, each.url, [run(each.text, "Hyperlink", italic=each.italic)]))
        else:
            made.append(run(each.text, italic=each.italic))
    return made


def field(paragraph: Paragraph, instruction: str, shown: str) -> None:
    """A value Word works out, such as PAGE."""
    made = element("w:fldSimple", w_instr=f" {instruction} ")
    made.append(run(shown))
    paragraph._p.append(made)  # noqa: SLF001


def add_chart(
    paragraph: Paragraph, document: Document, files: ChartFiles, width: int, height: int, about: str
) -> None:
    """A chart in the line of text, with its workbook, so that Word can edit it."""
    package = document.part.package
    number = 1 + sum(part.content_type == _CHART for part in package.iter_parts())
    workbook = Part(
        PackURI(f"/word/embeddings/chart{number}.xlsx"), _WORKBOOK, files.workbook, package
    )
    root = parse_xml(files.xml)
    chart = XmlPart(PackURI(f"/word/charts/chart{number}.xml"), _CHART, root, package)
    data = root.find(f"{{{_C}}}externalData")
    data.set(qn("r:id"), chart.relate_to(workbook, RT.PACKAGE))
    relation = document.part.relate_to(chart, RT.CHART)
    drawing = parse_xml(
        f"""<w:r {nsdecls("w")}><w:drawing>
        <wp:inline {nsdecls("wp")} distT="0" distB="0" distL="0" distR="0">
          <wp:extent cx="{width}" cy="{height}"/>
          <wp:docPr id="{900 + number}" name="Chart {number}"/>
          <a:graphic {nsdecls("a")}><a:graphicData uri="{_C}">
            <c:chart {nsdecls("r")} xmlns:c="{_C}" r:id="{relation}"/>
          </a:graphicData></a:graphic>
        </wp:inline></w:drawing></w:r>"""
    )
    drawing.find(f".//{qn('wp:docPr')}").set("descr", about)
    paragraph._p.append(drawing)  # noqa: SLF001
