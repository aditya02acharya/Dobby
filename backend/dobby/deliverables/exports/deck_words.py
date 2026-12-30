"""Puts words on a slide: their look, their links, and the numbers of their notes."""

from typing import Any

from pptx.enum.dml import MSO_THEME_COLOR
from pptx.text.text import _Paragraph
from pptx.util import Inches, Pt

from . import look
from .deck_template import Box, no_margins
from .notes import SourceNotes
from .tree import (
    Spans,
)


class SlideWords:
    """For one slide, whose sources are listed below it."""

    def __init__(self, notes: SourceNotes, *, on_dark: bool) -> None:
        self._notes = notes
        self.on_dark = on_dark
        self.cited: list[int] = []  # notes used so far, in order

    def cite(self, claim: int) -> int:
        number = self._notes.number(claim)
        if number not in self.cited:
            self.cited.append(number)
        return number

    def write(self, paragraph: _Paragraph, spans: Spans, size: int | None = None) -> None:
        for index, span in enumerate(spans):
            if span.line_break:
                paragraph.add_line_break()
                continue
            run = paragraph.add_run()
            if size:
                run.font.size = Pt(size)
            if span.claim is not None:
                number = self.cite(span.claim)
                again = index > 0 and spans[index - 1].claim is not None
                run.text = f",{number}" if again else str(number)
                if not self.on_dark:
                    run.font.color.theme_color = MSO_THEME_COLOR.HYPERLINK
                run._r.get_or_add_rPr().set("baseline", "30000")  # noqa: SLF001
                continue
            run.text = span.text
            run.font.bold, run.font.italic = span.bold or None, span.italic or None
            if span.strike:
                run._r.get_or_add_rPr().set("strike", "sngStrike")  # noqa: SLF001
            if span.code:
                run.font.name = look.CODE_FONT
            if span.url and not span.url.startswith("#"):
                run.hyperlink.address = span.url

    def box(self, slide: Any, box: Box, spans: Spans, size: int) -> Any:
        shape = slide.shapes.add_textbox(*(Inches(side) for side in box))
        no_margins(shape)
        shape.text_frame.word_wrap = True
        self.write(shape.text_frame.paragraphs[0], spans, size)
        return shape
