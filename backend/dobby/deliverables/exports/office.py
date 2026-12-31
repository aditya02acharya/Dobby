"""Prepares a Word file or presentation that the agent built itself, rather than from Markdown."""

import io
from typing import Any

from docx.document import Document
from pptx.dml.color import RGBColor
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.presentation import Presentation as Deck
from pptx.util import Emu, Pt

from dobby.evidence.marks import MARKER
from dobby.sources.extraction.slides import open_slides
from dobby.sources.extraction.word import open_word

from .label import Label
from .notes import Note, SourceNotes
from .numbered import number_everything
from .packages import read_package, read_xml, write_xml
from .word_parts import note_words, run

NOTES_HEADING = "Notes and sources"
_NOTES_ON_A_SLIDE = 7
# What is added to a deck of somebody else stands on white, whatever colours that deck has.
_GROUND, _INK = RGBColor(0xFF, 0xFF, 0xFF), RGBColor(0x1C, 0x1F, 0x24)


def finished_word(data: bytes, notes: SourceNotes, label: Label | None) -> bytes:
    if not _has_markers(data, "word/") and label is None:
        return data
    document = open_word(io.BytesIO(data))
    number_everything(document.element.body, notes)
    for part in document.part.package.iter_parts():  # footnotes, headers, comments and charts
        _number_part(part, notes)
    if notes.used:
        _heading(document, NOTES_HEADING)
        for note in notes.used:
            made = document.add_paragraph()
            made._p.append(run(f"[{note.number}] "))  # noqa: SLF001
            made._p.extend(note_words(document.part, note.parts))  # noqa: SLF001
    if label:
        first = document.element.body[0]
        for line in label.lines:
            made = document.add_paragraph()
            made.add_run(line).bold = line is label.lines[0]
            first.addprevious(made._p)  # noqa: SLF001
        for section in document.sections:
            header = section.header.paragraphs
            lead = header[0].insert_paragraph_before() if header else section.header.add_paragraph()
            lead.add_run(f"{label.short}, not complete").bold = True
    written = io.BytesIO()
    document.save(written)
    return written.getvalue()


def _number_part(part: Any, notes: SourceNotes) -> None:
    """The libraries give some parts as XML and leave others as they found them."""
    element = getattr(part, "_element", None)
    if element is not None:
        number_everything(element, notes)
    elif part.partname.ext == "xml" and b"[^c" in part.blob:
        root = read_xml(part.blob)
        if number_everything(root, notes):
            part._blob = write_xml(root)  # noqa: SLF001


def _heading(document: Document, text: str) -> None:
    has_style = "Heading 1" in document.styles  # a template may have only styles of its own
    made = document.add_paragraph(style="Heading 1" if has_style else None)
    made.add_run(text).bold = None if has_style else True


def _has_markers(data: bytes, folder: str) -> bool:
    """Also when a marker is cut into pieces. Asked before the libraries open the file, because
    `read_package` refuses one that would fill the memory."""
    return any(
        MARKER.search("".join(read_xml(content).itertext()))
        for path, content in read_package(data).items()
        if path.startswith(folder) and path.endswith(".xml")
    )


def finished_deck(data: bytes, notes: SourceNotes, label: Label | None) -> bytes:
    if not _has_markers(data, "ppt/") and label is None:
        return data
    deck = open_slides(io.BytesIO(data)).presentation
    for slide in deck.slides:
        before = len(notes.used)
        _number_part(slide.part, notes)
        for relation in slide.part.rels.values():
            if not relation.is_external and relation.reltype in (RT.NOTES_SLIDE, RT.CHART):
                _number_part(relation.target_part, notes)
        added = notes.used[before:]
        frame = slide.notes_slide.notes_text_frame if added else None
        if frame is not None:
            listed = "\n".join(f"[{note.number}] {note.text}" for note in added)
            frame.text = f"{frame.text}\n\nSources\n{listed}".strip()
    _, height = _size(deck)
    for start in range(0, len(notes.used), _NOTES_ON_A_SLIDE):
        _add_text_slide(deck, NOTES_HEADING, notes.used[start : start + _NOTES_ON_A_SLIDE])
    if label:
        for slide in deck.slides:
            box = slide.shapes.add_textbox(0, height - Pt(20), Pt(150), Pt(20))
            box.name = "Status"
            box.fill.solid()
            box.fill.fore_color.rgb = _GROUND
            words = box.text_frame.paragraphs[0].add_run()
            words.text, words.font.size = f"{label.short}, not complete", Pt(10)
            words.font.color.rgb = _INK
        if label.gaps:
            _add_text_slide(deck, "Still open", label.gaps)
    written = io.BytesIO()
    deck.save(written)
    return written.getvalue()


def _add_text_slide(deck: Deck, title: str, lines: list[Note] | list[str]) -> None:
    layouts = deck.slide_layouts
    blank = min(layouts, key=lambda layout: len(layout.placeholders))
    slide = deck.slides.add_slide(blank)
    for shape in list(slide.placeholders):
        shape._element.getparent().remove(shape._element)  # noqa: SLF001
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = _GROUND
    width, height = _size(deck)
    margin = width // 18
    box = slide.shapes.add_textbox(margin, margin, width - 2 * margin, height - 2 * margin)
    frame = box.text_frame
    frame.word_wrap = True
    head = frame.paragraphs[0].add_run()
    head.text, head.font.size, head.font.bold = title, Pt(24), True
    head.font.color.rgb = _INK
    for line in lines:
        paragraph = frame.add_paragraph()
        paragraph.space_before = Pt(6)
        parts = [(line, "")] if isinstance(line, str) else _pieces(line)
        for text, url in parts:
            made = paragraph.add_run()
            made.text, made.font.size = text, Pt(12)
            if url:
                made.hyperlink.address = url
            else:
                made.font.color.rgb = _INK


def _size(deck: Deck) -> tuple[int, int]:
    return deck.slide_width or Emu(9_144_000), deck.slide_height or Emu(6_858_000)


def _pieces(note: Note) -> list[tuple[str, str]]:
    return [(f"[{note.number}] ", ""), *((part.text, part.url) for part in note.parts)]
