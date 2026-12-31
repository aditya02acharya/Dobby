"""Word documents and templates, including the footnotes and tracked insertions others leave out."""

import re
from collections.abc import Iterator
from typing import Any, BinaryIO

from docx.document import Document
from docx.opc.constants import CONTENT_TYPE
from docx.opc.part import PartFactory
from docx.oxml.ns import qn
from docx.package import Package
from docx.parts.document import DocumentPart
from docx.parts.hdrftr import FooterPart, HeaderPart
from docx.text.paragraph import Paragraph
from lxml import etree  # ty: ignore[missing-module-member] (it is compiled)

from dobby.contract import Receipt

from .dates import stated_date, write_date
from .document import Extracted, lacking
from .kinds import Given
from .words import count
from .writer import TextFull, Writer, row, tidy

_HEADING = re.compile(r"^(?:heading|überschrift|titre|título)\s*(\d)$", re.IGNORECASE)
_NOTES = {"/word/footnotes.xml": "Footnotes", "/word/endnotes.xml": "Endnotes"}
_PARAGRAPH, _TABLE, _ROW, _CELL = qn("w:p"), qn("w:tbl"), qn("w:tr"), qn("w:tc")
_WRAPPERS = {qn("w:sdt"), qn("w:sdtContent"), qn("w:customXml")}
_TEXTS = {qn("w:t"), "{http://schemas.openxmlformats.org/officeDocument/2006/math}t"}
# A hyphen that does not break is an element of its own: without it, "5-10" would read 510.
_CHARACTERS = {qn("w:tab"): " ", qn("w:br"): " ", qn("w:cr"): " ", qn("w:noBreakHyphen"): "-"}
_REFERENCES = {qn("w:footnoteReference"), qn("w:endnoteReference")}
_TRACKED = (qn("w:ins"), qn("w:del"))
_PICTURE = qn("a:blip")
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
    with given.open() as file:
        document = open_word(file)
    writer = Writer(given.until)
    note = ""
    try:
        _write_body(writer, document)
        _write_notes(writer, document)
        _write_margins(writer, document)
    except TextFull:
        note = "The document is very long, and its end was not read."
    is_template = "template" in document.part.content_type.lower()
    what = _what(document, writer.text, is_template)
    if not writer.text and is_template:  # which is as it should be
        return Extracted(readable=False, receipt=Receipt(what=what), remark="It has no text.")
    if not writer.text:
        return Extracted.unreadable("It has no text.", what=what)
    facts = document.core_properties
    title = next((s.label for s in writer.sections), "")
    return Extracted(
        text=writer.text,
        outline=writer.sections,
        title=tidy(facts.title or "") or title,
        author=tidy(facts.author or "").replace("python-docx", ""),
        published_at=stated_date(writer.text),
        version=f"Last saved {write_date(facts.modified)}" if facts.modified else "",
        receipt=Receipt(what=what, missing=lacking(note, _comments(document))),
    )


def _what(document: Document, text: str, is_template: bool) -> str:
    body = document.element.body
    tables = sum(1 for _ in body.iter(_TABLE))
    pictures = sum(1 for _ in body.iter(_PICTURE))
    parts = [
        "Word template" if is_template else "",
        count(len(text.split()), "word"),
        count(tables, "table") if tables else "",
        count(pictures, "picture") if pictures else "",
        "with macros" if "macro" in document.part.content_type.lower() else "",
        "with tracked changes" if next(body.iter(*_TRACKED), None) is not None else "",
    ]
    return ", ".join(filter(None, parts))


def _comments(document: Document) -> str:
    for part in document.part.package.iter_parts():
        if part.partname == "/word/comments.xml":
            comments = etree.fromstring(part.blob, parser=etree.XMLParser(resolve_entities=False))
            if number := len(comments):
                was = "was" if number == 1 else "were"
                return f"{count(number, 'comment')} in the margin {was} not read."
    return ""


def open_word(file: BinaryIO) -> Document:
    """`docx.Document` turns away files with macros and templates, which hold text all the same."""
    main = Package.open(file).main_document_part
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
        column = table_row.grid_before
        cells = [""] * column
        for cell in _inside(table_row, _CELL):
            text = merged.get(column, "") if cell.vMerge == "continue" else _cell_text(cell)
            merged[column] = text
            # What stands behind a wide cell stays in its own column.
            cells += [text, *[""] * (cell.grid_span - 1)]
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


def _write_margins(writer: Writer, document: Document) -> None:
    """What stands above and below every page, such as the parties to a contract."""
    lines: dict[str, None] = {}  # each section can repeat them
    parts = (
        part
        for part in document.part.package.iter_parts()
        if isinstance(part, (HeaderPart, FooterPart))
    )
    for part in sorted(parts, key=lambda each: str(each.partname), reverse=True):
        for block in _inside(part.element, _PARAGRAPH, _TABLE):
            if block.tag == _TABLE:
                lines |= dict.fromkeys(row(cells) for cells in _rows(block) if any(cells))
            else:
                lines[paragraph_text(block)] = None
    if said := [each for each in lines if any(map(str.isalpha, each))]:
        writer.heading("Header and footer", 2)
        for line in said:
            writer.line(line)
