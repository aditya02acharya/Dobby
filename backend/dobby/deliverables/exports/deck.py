"""Writes presentations that the recipient can edit: real titles, bullets, tables and charts."""

import copy
import io
from dataclasses import replace
from typing import Any

from lxml import etree  # ty: ignore[missing-module-member] (it is compiled)
from pptx.enum.dml import MSO_THEME_COLOR
from pptx.enum.text import MSO_ANCHOR
from pptx.oxml.ns import qn
from pptx.text.text import TextFrame, _Paragraph
from pptx.util import Inches, Pt

from . import deck_template as template
from .deck_plan import (
    Line,
    LineKind,
    Room,
    SlidePlan,
    height,
    plan_slides,
    stacked,
)
from .deck_visuals import Visuals
from .deck_words import SlideWords
from .manuscript import Manuscript
from .plain import plain_text
from .tree import (
    Span,
    citations,
    words,
)

_STATEMENT = 180  # letters: a slide with only this much says one thing, and says it large
_SOURCE_LETTERS = 300  # on the two lines under a slide
_OPEN_POINTS = "Still open"


def write_deck(manuscript: Manuscript) -> bytes:
    return _Writer(manuscript).write()


class _Writer:
    def __init__(self, manuscript: Manuscript) -> None:
        self._manuscript = manuscript
        self._deck = template.new_deck()
        self._layouts = {layout.name: layout for layout in self._deck.slide_layouts}

    def write(self) -> bytes:
        manuscript, core = self._manuscript, self._deck.core_properties
        core.title, core.author = manuscript.title, "Dobby"
        core.created = core.modified = manuscript.written_at.replace(tzinfo=None)
        room = Room(template.INNER, template.BODY_HEIGHT)
        half = Room(template.TEXT_BESIDE, template.BODY_HEIGHT)
        plans = plan_slides(manuscript.blocks, room, half)
        if manuscript.label and manuscript.label.gaps:
            gaps = [Line(LineKind.BULLET, [Span(gap)]) for gap in manuscript.label.gaps]
            plans.append(SlidePlan([Span(_OPEN_POINTS)], gaps, text_size=18))
        for number, plan in enumerate(plans):
            self._slide(plan, first=number == 0)
        written = io.BytesIO()
        self._deck.save(written)
        return written.getvalue()

    # --- One slide -------------------------------------------------------------------------

    def _slide(self, plan: SlidePlan, *, first: bool) -> None:
        says = SlideWords(self._manuscript.notes, on_dark=plan.is_opening)
        slide = self._deck.slides.add_slide(self._layouts[_layout(plan)])
        title = slide.shapes.title
        assert title is not None  # noqa: S101 (every layout in use has one)
        says.write(title.text_frame.paragraphs[0], plan.title)
        if not plan.title:
            title._element.getparent().remove(title._element)  # noqa: SLF001
        body = next((s for s in slide.placeholders if s.placeholder_format.idx == 1), None)
        if plan.lines and body is not None:
            self._text(says, body.text_frame, plan)
        elif body is not None:
            body._element.getparent().remove(body._element)  # noqa: SLF001
        Visuals(slide, says, self._manuscript.pictures).place(plan)
        self._sources(says, slide)
        self._footer(slide, first=first)
        self._speaker_notes(says, slide, plan, first=first)

    def _text(self, says: SlideWords, frame: TextFrame, plan: SlidePlan) -> None:
        only_text = not plan.visuals and len(plan.lines) == 1 and not plan.is_opening
        statement = only_text and len(words(plan.lines[0].spans)) <= _STATEMENT
        if stacked(plan):
            needed = height(plan.lines, plan.text_size, template.INNER)
            shape = frame._parent  # noqa: SLF001
            template.place(shape, (template.LEFT, template.BODY_TOP, template.INNER, needed))
        for index, line in enumerate(plan.lines):
            paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
            size = 28 if statement and line.kind is LineKind.PLAIN else plan.text_size
            self._line(says, paragraph, line, None if plan.is_opening else size)

    def _line(self, says: SlideWords, paragraph: _Paragraph, line: Line, size: int | None) -> None:
        paragraph.level = line.level
        properties = paragraph._p.get_or_add_pPr()  # noqa: SLF001
        if line.kind is LineKind.NUMBER:
            properties.set("marL", str(Inches(0.35 * line.level + 0.42)))
            properties.set("indent", str(-Inches(0.42)))
            numbering = etree.SubElement(properties, qn("a:buAutoNum"))
            numbering.set("type", "arabicPeriod")
            if line.number != 1:
                numbering.set("startAt", str(line.number))
        elif line.kind is not LineKind.BULLET:
            properties.set("marL", str(Inches(0.35 * line.level)))
            properties.set("indent", "0")
            etree.SubElement(properties, qn("a:buNone"))
        spans = line.spans
        if line.kind is LineKind.HEADING:
            spans = [replace(span, bold=True) for span in spans]
        says.write(paragraph, spans, size)
        if line.kind is LineKind.QUOTE:
            for each in paragraph.runs:
                each.font.color.theme_color = MSO_THEME_COLOR.TEXT_2

    # --- Below the slide ---------------------------------------------------------------------

    def _sources(self, says: SlideWords, slide: Any) -> None:
        """A short line for the audience. The speaker notes have the full entries."""
        if not says.cited:
            return
        box = (template.LEFT, template.SOURCES_TOP, template.INNER, 0.42)
        shape = says.box(slide, box, [], 10)
        shape.name = "Sources"
        frame = shape.text_frame
        frame.vertical_anchor = MSO_ANCHOR.BOTTOM
        paragraph = frame.paragraphs[0]
        grouped: dict[tuple[str, str], list[str]] = {}
        for number in says.cited:
            note = self._manuscript.notes.used[number - 1]
            grouped.setdefault((note.label, note.url), []).append(str(number))
        each = max(18, (_SOURCE_LETTERS - 12 * len(grouped)) // len(grouped))
        for position, ((label, url), numbers) in enumerate(grouped.items()):
            lead = paragraph.add_run()
            lead.text = f"{'    ' if position else ''}{', '.join(numbers)}  "
            shown = paragraph.add_run()
            shown.text = label if len(label) <= each else f"{label[: each - 1]}…"
            if url and not says.on_dark:  # links have one colour, which is for light slides
                shown.hyperlink.address = url
            colour = MSO_THEME_COLOR.BACKGROUND_1 if says.on_dark else MSO_THEME_COLOR.TEXT_2
            for run in (lead, shown):
                run.font.size = Pt(10)
                run.font.color.theme_color = colour

    def _footer(self, slide: Any, *, first: bool) -> None:
        label = self._manuscript.label
        for shape in slide.slide_layout.placeholders:
            kind = shape._element.find(f".//{qn('p:ph')}").get("type")  # noqa: SLF001
            if kind not in ("ftr", "sldNum") or (first and kind == "sldNum"):
                continue
            own = copy.deepcopy(shape._element)  # noqa: SLF001
            slide.shapes._spTree.append(own)  # noqa: SLF001
            if kind == "ftr":
                title = "" if first else self._manuscript.title
                shown = f"{label.short}, not complete" if label else ""
                _set_words(own, "   |   ".join(filter(None, [shown, title])))

    def _speaker_notes(self, says: SlideWords, slide: Any, plan: SlidePlan, *, first: bool) -> None:
        parts = [plain_text(plan.notes, self._manuscript.notes)] if plan.notes else []
        for claim in citations(plan.notes):  # a source named only by the speaker is listed too
            says.cite(claim)
        if says.cited:
            entries = [self._manuscript.notes.used[number - 1] for number in says.cited]
            listed = "\n".join(f"[{note.number}] {note.text_with_address}" for note in entries)
            parts.append(f"Sources\n{listed}")
        if first and self._manuscript.label:
            parts.append("\n".join(self._manuscript.label.lines))
        if parts:
            frame = slide.notes_slide.notes_text_frame
            assert frame is not None  # noqa: S101 (python-pptx makes one with every notes page)
            frame.text = "\n\n".join(parts)


def _layout(plan: SlidePlan) -> str:
    if plan.is_opening:
        return template.OPENING
    if not plan.lines and not plan.visuals:
        return template.SECTION
    if not plan.lines:
        return template.TITLE_ONLY
    return template.BESIDE if plan.visuals and not stacked(plan) else template.CONTENT


def _set_words(shape: Any, text: str) -> None:
    body = shape.find(qn("p:txBody"))
    for old in body.findall(qn("a:p")):
        body.remove(old)
    paragraph = etree.SubElement(body, qn("a:p"))
    run = etree.SubElement(paragraph, qn("a:r"))
    etree.SubElement(run, qn("a:t")).text = text
