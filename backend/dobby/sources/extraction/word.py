"""Word documents (.docx), including the footnotes and tracked insertions others leave out."""

import io
import re
from collections.abc import Iterator
from typing import Any

from docx.document import Document
from docx.opc.constants import CONTENT_TYPE
from docx.opc.part import PartFactory
from docx.oxml.ns import qn
from docx.package import Package
from docx.parts.document import DocumentPart
from docx.text.paragraph import Paragraph
from lxml import etree  # ty: ignore[missing-module-member] (it is compiled)

from .dates import stated_date, write_date
from .document import Extracted
from .kinds import Given
from .writer import TextFull, Writer, row, tidy

_HEADING = re.compile(r"^(?:heading|überschrift|titre|título)\s*(\d)$", re.IGNORECASE)
_NOTES = {"/word/footnotes.xml": "Footnotes", "/word/endnotes.xml": "Endnotes"}
_PARAGRAPH, _TABLE, _ROW, _CELL = qn("w:p"), qn("w:tbl"), qn("w:tr"), qn("w:tc")
_WRAPPERS = {qn("w:sdt"), qn("w:sdtContent"), qn("w:customXml")}
_TEXTS = {qn("w:t"), "{http://schemas.openxmlformats.org/officeDocument/2006/math}t"}
# A hyphen that does not break is an element of its own: without it, "5-10" would read 510.
_CHARACTERS = {qn("w:tab"): " ", qn("w:br"): " ", qn("w:cr"): " ", qn("w:noBreakHyphen"): "-"}
_REFERENCES = {qn("w:footnoteReference"), qn("w:endnoteReference")}
_ID, _TYPE = qn("w:id"), qn("w:type")
# Removed by a tracked change, or a second copy of a drawing for old versions of Word.
_LEFT_OUT = {
    qn("w:del"),
    qn("w:moveFrom"),
    "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback",
}

_ALSO_WORD = (
    "application/vnd.ms-word.document.macroEnabled.main+xml",
    "application/vnd.ms-word.template.macroEnabledTemplate.main+xml",
    CONTENT_TYPE.WML_DOCUMENT_MAIN.replace("document.main", "template.main"),
)
PartFactory.part_type_for |= dict.fromkeys(_ALSO_WORD, DocumentPart)


def read_word(given: Given) -> Extracted:
    document = _open(given.data)
    writer = Writer(given.until)
    note = ""
    try:
        _write_body(writer, document)
        _write_notes(writer, document)
    except TextFull:
        note = "The document is very long, and its end was not read."
    if not writer.text:
        return Extracted.unreadable("This document has no text. It may hold only pictures.")
    facts = document.core_properties
    title = next((s.label for s in writer.sections), "")
    return Extracted(
        text=writer.text,
        outline=writer.sections,
        title=tidy(facts.title or "") or title,
        author=tidy(facts.author or "").replace("python-docx", ""),
        published_at=stated_date(writer.text),
        version=f"Last saved {write_date(facts.modified)}" if facts.modified else "",
        note=note,
    )


def _open(data: bytes) -> Document:
    """`docx.Document` turns away files with macros and templates, which hold text all the same."""
    main = Package.open(io.BytesIO(data)).main_document_part
    if not isinstance(main, DocumentPart):
        raise TypeError(f"not a Word document but {main.content_type}")
    return main.document


def _write_body(writer: Writer, document: Document) -> None:
    for block in _inside(document.element.body, _PARAGRAPH, _TABLE):
        if block.tag == _TABLE:
            for cells in _rows(block):
                writer.line(row(cells))
            writer.line("")
            continue
        paragraph = Paragraph(block, document._body)  # noqa: SLF001
        text = paragraph_text(block)
        level = _heading_level(paragraph)
        if not text:
            continue
        if level:
            writer.heading(text, level)
        elif _in_list(paragraph):
            writer.line(f"- {text}")
        else:
            writer.paragraph(text)


def _inside(element: etree._Element, *tags: str) -> Iterator[Any]:
    """Elements with these tags, also when form fields and the like are wrapped around them."""
    for inner in element:
        if inner.tag in tags:
            yield inner
        elif inner.tag in _WRAPPERS:
            yield from _inside(inner, *tags)


def _rows(table: etree._Element) -> Iterator[list[str]]:
    """A cell that is merged over several rows is given in each, because it is about each."""
    merged: dict[int, str] = {}  # by column
    for table_row in _inside(table, _ROW):
        cells: list[str] = []
        column = table_row.grid_before
        for cell in _inside(table_row, _CELL):
            text = merged.get(column, "") if cell.vMerge == "continue" else _cell_text(cell)
            merged[column] = text
            cells.append(text)
            column += cell.grid_span
        yield cells


def _cell_text(cell: etree._Element) -> str:
    words: list[str] = []
    for block in _inside(cell, _PARAGRAPH, _TABLE):
        if block.tag == _TABLE:
            words += [word for cells in _rows(block) for word in cells]
        else:
            words.append(paragraph_text(block))
    return " ".join(filter(None, words))


def paragraph_text(paragraph: etree._Element) -> str:
    return tidy("".join(_words(paragraph)))


def _words(element: etree._Element) -> Iterator[str]:
    for inner in element:
        if inner.tag in _LEFT_OUT:
            continue
        if inner.tag in _TEXTS:
            yield inner.text or ""
        elif inner.tag in _CHARACTERS:
            yield _CHARACTERS[inner.tag]
        elif inner.tag in _REFERENCES:
            yield f"[{inner.get(_ID)}]"
        else:
            if inner.tag == _PARAGRAPH:  # in a text box
                yield " "
            yield from _words(inner)


def _heading_level(paragraph: Paragraph) -> int:
    name = (paragraph.style.name or "") if paragraph.style is not None else ""
    if name.lower() == "title":
        return 1
    match = _HEADING.match(name)
    return int(match[1]) if match else 0


def _in_list(paragraph: Paragraph) -> bool:
    name = (paragraph.style.name or "") if paragraph.style is not None else ""
    return name.startswith("List") or paragraph._p.find(f".//{qn('w:numPr')}") is not None  # noqa: SLF001


def _write_notes(writer: Writer, document: Document) -> None:
    for part in document.part.package.iter_parts():
        heading = _NOTES.get(str(part.partname))
        if not heading:
            continue
        notes = etree.fromstring(part.blob, parser=etree.XMLParser(resolve_entities=False))
        lines = [
            f"[{note.get(_ID)}] {text}"
            for note in notes
            if note.get(_TYPE) is None and (text := paragraph_text(note))
        ]
        if lines:
            writer.heading(heading, 2)
            for line in lines:
                writer.paragraph(line)
