"""What the writer of a presentation has to know about the template it fills.

There is one way to write a deck. Dobby's own template, a look that somebody gave, and Dobby's
template in the colours of a look only differ in what stands here.
"""

import io
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from xml.sax.saxutils import quoteattr

from pptx import Presentation
from pptx.enum.dml import MSO_THEME_COLOR
from pptx.opc.constants import CONTENT_TYPE as CT
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.presentation import Presentation as Deck
from pptx.util import Inches

from dobby.contract import Look
from dobby.deliverables.looks.layouts import (
    Layout,
    SlideKind,
    Spot,
    beside_places,
    chosen,
    read_layouts,
)
from dobby.deliverables.looks.parts import cleaned
from dobby.deliverables.looks.slides import RULES

from . import deck_template as own
from .deck_plan import Room, Rooms, Setting
from .deck_template import Box
from .look import OWN, Palette, Pattern, accents_of, colours_of, palette_from
from .packages import read_package, write_package
from .shades import contrast, mixed

_READABLE = 4.5
_SMALLEST_TEXT, _SMALLEST_TITLE = 14, 20
_SIZES = (40, 36, 32, 28, 24, 22, 20, 18, 16, 14)
_INSET = (0.1, 0.05)  # what Office leaves free inside a text box, sideways and above
_STRIP = 0.28  # for the sources under a slide
_BETWEEN = 0.3
_TEXT_SHARE = 0.42  # of the width, when something stands beside it
_LOWEST = 0.96  # share of the slide; below it, projectors and printers cut things off
_WIDE_FACES = frozenset(
    {"arial black", "comic sans ms", "courier new", "lucida sans", "tahoma", "verdana"}
)
_NARROW_FACES = frozenset({"aptos", "arial narrow", "calibri", "calibri light", "carlito"})

_TABLE_STYLES = (
    b'<a:tblStyleLst xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    b'def="{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}"/>'
)

type Ink = MSO_THEME_COLOR | str  # a colour of the theme by its name, or "0B3C49"


@dataclass(frozen=True)
class Title:
    """How much a title holds before it has to be set smaller."""

    room: Room
    setting: Setting


@dataclass(frozen=True)
class Place:
    """A layout for one kind of slide, and where things stand on it. Lengths are in inches."""

    layout: Any
    text: Box
    visual: Box  # for charts, tables and pictures
    sources: Box
    body: int | None = None  # the placeholder for text
    setting: Setting | None = None  # None: words keep the size of the layout, whatever they are
    writes_sizes: bool = False  # also the size that the layout has already
    without_bullets: frozenset[int] = frozenset()  # levels of text where a list needs its own
    title: Title | None = None  # None: a title keeps its size
    inset: tuple[float, float] = (0.0, 0.0)
    moves_text: bool = False  # the layout has its text elsewhere than `text`
    title_ink: Ink | None = None  # where the layout's own cannot be read; None: as it has it
    text_ink: Ink | None = None
    ink: Ink | None = None  # for words outside placeholders; None: as the theme has it
    quiet: Ink = MSO_THEME_COLOR.TEXT_2
    links: bool = True  # their colour can be read on this background
    footer_letters: int = 1_000
    label_ink: str | None = None  # when the footer is too faint to say that work is not complete
    palette: Palette = OWN

    @property
    def room(self) -> Room:
        return Room(self.text[2] - 2 * self.inset[0], self.text[3] - 2 * self.inset[1])


@dataclass(frozen=True)
class DeckStyle:
    deck: Deck
    places: Mapping[SlideKind, Place]
    rooms: Rooms
    statement: int | None  # points for a slide that says one thing; None: no different
    font: str = ""  # for words outside placeholders; empty: that of the theme


def style_for(pattern: Pattern | None) -> DeckStyle:
    if pattern is None or pattern.is_word:
        grid = own.Grid()
        return _own(own.new_deck(own.Theme(), grid), grid, OWN)
    if pattern.fills:
        return _given(pattern)
    return _borrowed(pattern.look)


# --- Dobby's own ------------------------------------------------------------------------------

_NAMES = {
    own.OPENING: SlideKind.OPENING,
    own.CONTENT: SlideKind.CONTENT,
    own.SECTION: SlideKind.SECTION,
    own.BESIDE: SlideKind.BESIDE,
    own.TITLE_ONLY: SlideKind.TITLE_ONLY,
}


def _own(deck: Deck, grid: own.Grid, palette: Palette) -> DeckStyle:
    setting = Setting()
    places = {}
    for layout in deck.slide_layouts:
        kind = _NAMES.get(layout.name)
        if kind is None:
            continue
        opening, beside = kind is SlideKind.OPENING, kind is SlideKind.BESIDE
        places[kind] = Place(
            layout,
            text=grid.text_beside if beside else grid.text,
            visual=grid.visual_beside if beside else grid.text,
            sources=(own.LEFT, own.SOURCES_TOP, grid.inner, 0.42),
            body=None if kind is SlideKind.TITLE_ONLY else 1,
            setting=None if opening else setting,
            writes_sizes=True,
            quiet=MSO_THEME_COLOR.BACKGROUND_1 if opening else MSO_THEME_COLOR.TEXT_2,
            links=not opening,
            palette=palette,
        )
    rooms = Rooms(
        Room(grid.inner, own.BODY_HEIGHT),
        Room(grid.beside, own.BODY_HEIGHT),
        grid.inner * 0.56,
        setting,
    )
    return DeckStyle(deck, places, rooms, statement=28)


def _borrowed(look: Look) -> DeckStyle:
    """Dobby's own layouts in the colours, typefaces and shape of a look."""
    colours = colours_of(look)
    accents = accents_of(colours) or [*OWN.series]
    paper = next((each.background[1:] for each in look.layouts if each.background), "")
    paper = paper or colours.get("lt1", "FFFFFF")
    inks = [colours[name] for name in ("dk1", "lt1", "dk2", "lt2") if name in colours]
    ink = max([*inks, "000000", "FFFFFF"][: len(inks) or 2], key=lambda each: contrast(each, paper))
    palette = palette_from(accents, ink, paper, look.body.face or OWN.font)
    dark = [
        name
        for name, value in colours.items()
        if name.startswith("accent") and contrast(mixed(value, "000000", 0.65), paper) >= _READABLE
    ]
    theme = own.Theme(
        heading_font=look.heading.face or own.Theme.heading_font,
        font=palette.font,
        ink=ink,
        paper=paper,
        quiet=palette.quiet,
        faint=palette.faint,
        accents=tuple((accents * 6)[:6]),
        link=palette.accent,
        dark=next(iter(dark), None),
    )
    grid = own.grid_for(look.ratio)
    written = io.BytesIO()
    own.new_deck(theme, grid).save(written)
    # The empty presentation that ours is made from has properties and words of its own.
    clean = write_package(cleaned(read_package(written.getvalue()), RULES))
    return _own(Presentation(io.BytesIO(clean)), grid, palette)


# --- a look that somebody gave ----------------------------------------------------------------


def _given(pattern: Pattern) -> DeckStyle:
    deck = Presentation(io.BytesIO(pattern.base))
    _add_table_styles(deck)
    found = chosen(read_layouts(deck))
    if found is None:  # it was read by other rules than today's
        return _borrowed(pattern.look)
    reader = _Reader(deck, pattern.look)
    content = found[SlideKind.CONTENT]
    places = {kind: reader.place(kind, layout, content) for kind, layout in found.items()}
    whole, half = places[SlideKind.CONTENT], places[SlideKind.BESIDE]
    assert whole.setting is not None  # noqa: S101 (only the opening may be without)
    rooms = Rooms(whole.room, half.room, half.visual[2], whole.setting)
    return DeckStyle(deck, places, rooms, statement=None, font=reader.font)


def _add_table_styles(deck: Deck) -> None:
    """Without this part LibreOffice, which draws the pages, puts a black grid on every table."""
    if not any(each.reltype == RT.TABLE_STYLES for each in deck.part.rels.values()):
        path, package = PackURI("/ppt/tableStyles.xml"), deck.part.package
        made = Part(path, CT.PML_TABLE_STYLES, package, _TABLE_STYLES)
        deck.part.relate_to(made, RT.TABLE_STYLES)


class _Reader:
    def __init__(self, deck: Deck, look: Look) -> None:
        self._look = look
        self._accents = accents_of(colours_of(look))
        self._width = (deck.slide_width or 1) / Inches(1)
        self._height = (deck.slide_height or 1) / Inches(1)
        theme = deck.slide_master.part.part_related_by(RT.THEME).blob
        self.font = "" if quoteattr(look.body.face).encode() in theme else look.body.face

    def place(self, kind: SlideKind, layout: Layout, content: Layout) -> Place:
        title, body = layout.title, next(iter(layout.bodies), None)
        assert title is not None  # noqa: S101 (`chosen` takes only layouts with one)
        text = visual = self._box(body or content.bodies[0])
        beside = beside_places(layout) if kind is SlideKind.BESIDE else None
        if beside:
            body = beside[0]
            text, visual = self._box(beside[0]), self._box(beside[1])
        elif kind is SlideKind.BESIDE:  # the layout has one wide text, which is shared out
            left, top, width, tall = text
            half = width * _TEXT_SHARE
            text = (left, top, half, tall)
            visual = (left + half + _BETWEEN, top, width - half - _BETWEEN, tall)
        under = title.box.bottom * self._height
        if visual[1] < under < visual[1] + visual[3]:
            visual = (visual[0], under, visual[2], visual[1] + visual[3] - under)
        bottom, sources = self._sources(layout, text, visual)
        lower = _until(text, bottom)
        written = body or content.bodies[0]
        # Charts and tables stand on the slide itself, and not on the ground that a text may have.
        by_title = kind is SlideKind.OPENING or written.is_filled
        title_ink = layout.ink_instead(title)
        text_ink = (layout if body else content).ink_instead(written)
        colour = (title_ink or title.colour) if by_title else (text_ink or written.colour)
        paper = layout.background or ("FFFFFF" if contrast(colour, "FFFFFF") >= 3 else "000000")
        setting = _setting(body, self._look.body.face, _SMALLEST_TEXT) if body else None
        return Place(
            layout.layout,
            text=lower,
            visual=_inside(_until(visual, bottom)),
            sources=sources,
            body=body.idx if body else None,
            setting=setting,
            title=Title(
                _room(self._box(title)), _setting(title, self._look.heading.face, _SMALLEST_TITLE)
            ),
            inset=_INSET,
            without_bullets=body.without_bullets if body else frozenset(),
            moves_text=lower != text or (kind is SlideKind.BESIDE and beside is None),
            title_ink=title_ink,
            text_ink=text_ink,
            ink=colour,
            quiet=_quiet(layout, colour, paper),
            links=contrast(layout.scheme.named("hlink") or colour, paper) >= _READABLE,
            footer_letters=self._footer_letters(layout),
            label_ink=self._label_ink(layout, colour, paper),
            palette=palette_from(self._accents, colour, paper, self._look.body.face),
        )

    def _box(self, spot: Spot) -> Box:
        box = spot.box
        across, down = self._width, self._height
        return (box.x * across, box.y * down, box.w * across, box.h * down)

    def _footer_letters(self, layout: Layout) -> int:
        for spot in layout.spots:
            if spot.type == "ftr":
                return int(_room(self._box(spot)).width * 72 / (spot.size * 0.5))
        return 0

    @staticmethod
    def _label_ink(layout: Layout, ink: str, paper: str) -> str | None:
        def is_readable(colour: str) -> bool:
            return contrast(colour, paper) >= _READABLE

        if all(is_readable(spot.colour) for spot in layout.spots if spot.type == "ftr"):
            return None
        return next(filter(is_readable, filter(None, (ink, layout.scheme.named("tx1")))), ink)

    def _sources(self, layout: Layout, text: Box, visual: Box) -> tuple[float, Box]:
        """Where the content has to end, and the strip below it."""
        footers = [s.box.y for s in layout.spots if s.role == "footer" and s.box.y > 0.75]
        end = min([*footers, _LOWEST]) * self._height
        lowest = max(text[1] + text[3], visual[1] + visual[3])
        bottom = min(lowest, end - _STRIP)
        left = min(text[0], visual[0]) + _INSET[0]
        right = max(text[0] + text[2], visual[0] + visual[2]) - _INSET[0]
        return bottom, (left, end - _STRIP, right - left, _STRIP)


def _setting(spot: Spot, face: str, smallest: int) -> Setting:
    size = max(round(spot.size), 1)
    name = face.casefold()
    letter = 0.6 if name in _WIDE_FACES else 0.5 if name in _NARROW_FACES else 0.54
    sizes = (size, *(each for each in _SIZES if smallest <= each < size))
    return Setting(sizes, letter, 1.2 * spot.line, spot.gap / size)


def _quiet(layout: Layout, ink: str, paper: str) -> Ink:
    second = layout.scheme.named("tx2")
    readable = second and contrast(second, paper) >= _READABLE and layout.background
    return MSO_THEME_COLOR.TEXT_2 if readable else ink


def _room(box: Box) -> Room:
    return Room(box[2] - 2 * _INSET[0], box[3] - 2 * _INSET[1])


def _inside(box: Box) -> Box:
    """Charts and tables start where the words start."""
    across, down = _INSET
    return (box[0] + across, box[1] + down, box[2] - 2 * across, box[3] - 2 * down)


def _until(box: Box, bottom: float) -> Box:
    return (box[0], box[1], box[2], min(box[3], bottom - box[1]))
