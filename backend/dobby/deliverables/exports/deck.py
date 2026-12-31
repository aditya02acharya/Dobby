"""Writes presentations that the recipient can edit: real titles, bullets, tables and charts."""

import copy
import io
from dataclasses import replace
from typing import Any

from lxml import etree  # ty: ignore[missing-module-member] (it is compiled)
from pptx.enum.text import MSO_ANCHOR
from pptx.oxml.ns import qn
from pptx.text.text import _Paragraph
from pptx.util import Inches, Pt

from dobby.deliverables.looks.layouts import SlideKind

from .deck_plan import (
    Line,
    LineKind,
    SlidePlan,
    fitting,
    height,
    plan_slides,
    stacked,
)
from .deck_style import Place, Title, style_for
from .deck_template import Box, place
from .deck_visuals import Visuals
from .deck_words import SlideWords, paint
from .manuscript import Manuscript
from .plain import plain_text
from .tree import (
    Span,
    citations,
    words,
)

_STATEMENT = 180  # letters: a slide with only this much says one thing, and says it large
_SOURCE_SIZE = 10  # points, for the sources under a slide
_OPEN_POINTS = "Still open"


def write_deck(manuscript: Manuscript) -> bytes:
    return _Writer(manuscript).write()


class _Writer:
    def __init__(self, manuscript: Manuscript) -> None:
        self._manuscript = manuscript
        self._style = style_for(manuscript.pattern)
        self._deck = self._style.deck

    def write(self) -> bytes:
        manuscript, core = self._manuscript, self._deck.core_properties
        core.title, core.author = manuscript.title, "Dobby"
        core.created = core.modified = manuscript.written_at.replace(tzinfo=None)
        rooms = self._style.rooms
        plans = plan_slides(manuscript.blocks, rooms)
        if manuscript.label and manuscript.label.gaps:
            gaps = [Line(LineKind.BULLET, [Span(gap)]) for gap in manuscript.label.gaps]
            plans.append(SlidePlan([Span(_OPEN_POINTS)], gaps, text_size=rooms.setting.split))
        for number, plan in enumerate(plans):
            self._slide(plan, first=number == 0)
        written = io.BytesIO()
        self._deck.save(written)
        return written.getvalue()

    # --- One slide -------------------------------------------------------------------------

    def _slide(self, plan: SlidePlan, *, first: bool) -> None:
        where = self._place_for(plan)
        says = SlideWords(self._manuscript.notes, where, self._style.font)
        slide = self._deck.slides.add_slide(where.layout)
        title = slide.shapes.title
        assert title is not None  # noqa: S101 (every layout in use has one)
        size = _title_size(plan, where.title) if where.title else None
        says.write_placed(title.text_frame.paragraphs[0], plan.title, size, where.title_ink)
        filled = [title] if plan.title else []
        body = next((s for s in slide.placeholders if s.placeholder_format.idx == where.body), None)
        if plan.lines and body is not None:
            self._text(says, body, plan, where)
            filled.append(body)
        for spare in list(slide.placeholders):
            if all(spare.shape_id != each.shape_id for each in filled):
                spare._element.getparent().remove(spare._element)  # noqa: SLF001
        Visuals(slide, where, self._style.rooms, says, self._manuscript.pictures).place(plan)
        self._sources(says, slide, where)
        self._footer(says, slide, where, first=first)
        self._speaker_notes(says, slide, plan, first=first)

    def _place_for(self, plan: SlidePlan) -> Place:
        kind = _kind(plan)
        if plan.lines and self._style.places[kind].body is None:
            kind = SlideKind.CONTENT
        return self._style.places[kind]

    def _text(self, says: SlideWords, shape: Any, plan: SlidePlan, where: Place) -> None:
        only_text = not plan.visuals and len(plan.lines) == 1 and not plan.is_opening
        statement = only_text and len(words(plan.lines[0].spans)) <= _STATEMENT
        size = self._text_size(plan, where)
        rooms = self._style.rooms
        if stacked(plan):
            needed = height(plan.lines, plan.text_size, rooms.whole.width, rooms.setting)
            left, top, width, _ = where.text
            place(shape, (left, top, width, needed + 2 * where.inset[1]))
        elif where.moves_text:
            place(shape, where.text)
        frame = shape.text_frame
        for index, line in enumerate(plan.lines):
            paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
            large = self._style.statement if statement and line.kind is LineKind.PLAIN else None
            self._line(says, paragraph, line, where, large or size)

    def _text_size(self, plan: SlidePlan, where: Place) -> int | None:
        """None when the words have room as the layout sets them: then its own size stands."""
        if where.setting is None:
            return None
        size = plan.text_size
        if plan.is_opening:
            size = fitting(plan.lines, where.room, where.setting) or where.setting.sizes[-1]
        return size if where.writes_sizes or size != where.setting.sizes[0] else None

    def _line(
        self, says: SlideWords, paragraph: _Paragraph, line: Line, where: Place, size: int | None
    ) -> None:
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
        elif line.level in where.without_bullets:
            properties.set("marL", str(Inches(0.35 * line.level + 0.3)))
            properties.set("indent", str(-Inches(0.3)))
            etree.SubElement(properties, qn("a:buFont")).set("typeface", "Arial")
            etree.SubElement(properties, qn("a:buChar")).set("char", "•")
        spans = line.spans
        if line.kind is LineKind.HEADING:
            spans = [replace(span, bold=True) for span in spans]
        says.write_placed(paragraph, spans, size, where.text_ink)
        if line.kind is LineKind.QUOTE:
            for each in paragraph.runs:
                paint(each, where.quiet)

    # --- Below the slide ---------------------------------------------------------------------

    def _sources(self, says: SlideWords, slide: Any, where: Place) -> None:
        """A short line for the audience. The speaker notes have the full entries."""
        if not says.cited:
            return
        shape = says.box(slide, where.sources, [], _SOURCE_SIZE)
        shape.name = "Sources"
        frame = shape.text_frame
        frame.vertical_anchor = MSO_ANCHOR.BOTTOM
        paragraph = frame.paragraphs[0]
        grouped: dict[tuple[str, str], list[str]] = {}
        for number in says.cited:
            note = self._manuscript.notes.used[number - 1]
            grouped.setdefault((note.label, note.url), []).append(str(number))
        each = max(18, (_letters_in(where.sources) - 12 * len(grouped)) // len(grouped))
        for position, ((label, url), numbers) in enumerate(grouped.items()):
            lead = paragraph.add_run()
            lead.text = f"{'    ' if position else ''}{', '.join(numbers)}  "
            shown = paragraph.add_run()
            shown.text = label if len(label) <= each else f"{label[: each - 1]}…"
            if url and where.links:
                shown.hyperlink.address = url
            for run in (lead, shown):
                run.font.size = Pt(_SOURCE_SIZE)
                paint(run, where.quiet)
                says.dress(run, None)

    def _footer(self, says: SlideWords, slide: Any, where: Place, *, first: bool) -> None:
        label = self._manuscript.label
        shown = f"{label.short}, not complete" if label else ""
        for shape in slide.slide_layout.placeholders:
            kind = shape._element.find(f".//{qn('p:ph')}").get("type")  # noqa: SLF001
            if kind not in ("ftr", "sldNum") or (first and kind == "sldNum"):
                continue
            own = copy.deepcopy(shape._element)  # noqa: SLF001
            slide.shapes._spTree.append(own)  # noqa: SLF001
            if kind == "ftr":
                title = "" if first else self._manuscript.title
                both = "   |   ".join(filter(None, [shown, title]))
                words_shown = both if len(both) <= where.footer_letters else shown or title
                _set_words(own, words_shown, where.label_ink if shown else None)
                _bring_style(own, slide.slide_layout.slide_master)
                shown = ""
        if shown:  # the layout has no footer, and nobody may take the work for complete
            left, top, width, tall = where.sources
            says.box(slide, (left, top + tall, width, 0.2), [Span(shown)], 9).name = "Status"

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


def _kind(plan: SlidePlan) -> SlideKind:
    if plan.is_opening:
        return SlideKind.OPENING
    if not plan.lines and not plan.visuals:
        return SlideKind.SECTION
    if not plan.lines:
        return SlideKind.TITLE_ONLY
    beside = plan.visuals and not stacked(plan)
    return SlideKind.BESIDE if beside else SlideKind.CONTENT


def _title_size(plan: SlidePlan, title: Title) -> int | None:
    """None when it has room as the layout sets it."""
    lines = [Line(LineKind.PLAIN, plan.title)]
    size = fitting(lines, title.room, title.setting) or title.setting.sizes[-1]
    return size if size != title.setting.sizes[0] else None


def _letters_in(strip: Box) -> int:
    """About how many letters of a source line have room."""
    rows = max(1, int(strip[3] * 72 / (_SOURCE_SIZE * 1.2)))
    return min(300, int(rows * strip[2] * 72 / (_SOURCE_SIZE * 0.5)))


def _bring_style(footer: Any, master: Any) -> None:
    """LibreOffice, which draws the pages, does not look for it in the master."""
    path = f"{qn('p:txBody')}/{qn('a:lstStyle')}"
    own = footer.find(path)
    for shape in master.placeholders:
        element = shape._element  # noqa: SLF001
        if element.find(f".//{qn('p:ph')}").get("type") == "ftr" and own is not None:
            own.extend(copy.deepcopy(each) for each in element.find(path) if not len(own))


def _set_words(shape: Any, text: str, ink: str | None) -> None:
    body = shape.find(qn("p:txBody"))
    for old in body.findall(qn("a:p")):
        body.remove(old)
    paragraph = etree.SubElement(body, qn("a:p"))
    run = etree.SubElement(paragraph, qn("a:r"))
    if ink is not None:
        fill = etree.SubElement(etree.SubElement(run, qn("a:rPr")), qn("a:solidFill"))
        etree.SubElement(fill, qn("a:srgbClr")).set("val", ink)
    etree.SubElement(run, qn("a:t")).text = text
