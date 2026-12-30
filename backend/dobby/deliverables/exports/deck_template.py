"""Dobby's own template for presentations: its slide master, layouts, colours and fonts. With
other colours and fonts it also serves for a look that has too few layouts to fill.

It is made from the empty presentation that comes with python-pptx. Everything is set in the theme
and the master, so that the recipient can restyle a whole deck in one place.
"""

from dataclasses import dataclass
from typing import Any

from lxml import etree  # ty: ignore[missing-module-member] (it is compiled)
from pptx import Presentation
from pptx.enum.text import MSO_ANCHOR
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn
from pptx.presentation import Presentation as Deck
from pptx.util import Inches

from . import look

HEIGHT = 7.5  # inches, as all lengths here
LEFT = 0.75
BODY_TOP, BODY_HEIGHT = 1.65, 4.8
SOURCES_TOP = 6.5
_FOOTER_TOP = 6.98
_BETWEEN = 0.5

OPENING, CONTENT, SECTION, BESIDE, TITLE_ONLY = (
    "Title Slide",
    "Title and Content",
    "Section Header",
    "Two Content",
    "Title Only",
)
_KEPT = {OPENING, CONTENT, SECTION, BESIDE, TITLE_ONLY, "Blank"}
_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
_TEXT_LEVELS = ((20, 0.0), (18, 0.35), (16, 0.7), (16, 1.05))  # size, where the bullet stands

type Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class Grid:
    """Where things stand across the slide. How high they stand is always the same."""

    width: float = 13.333
    inner: float = 11.833
    beside: float = 4.75  # for text next to a chart, table or picture

    @property
    def text(self) -> Box:
        return (LEFT, BODY_TOP, self.inner, BODY_HEIGHT)

    @property
    def text_beside(self) -> Box:
        return (LEFT, BODY_TOP, self.beside, BODY_HEIGHT)

    @property
    def visual_beside(self) -> Box:
        left = LEFT + self.beside + _BETWEEN
        return (left, BODY_TOP, LEFT + self.inner - left, BODY_HEIGHT)

    @property
    def footers(self) -> dict[str, Box]:
        return {
            "ftr": (LEFT, _FOOTER_TOP, min(9.0, self.inner - 1.5), 0.3),
            "sldNum": (LEFT + self.inner - 1.0, _FOOTER_TOP, 1.0, 0.3),
        }

    def opening(self, *, title: bool) -> Box:
        wide = min(10.6, self.inner)
        return (LEFT, 1.6, wide, 2.3) if title else (LEFT, 4.15, wide, 1.6)


def grid_for(ratio: float) -> Grid:
    """For slides of another shape, such as 4 to 3."""
    inner = HEIGHT * max(ratio, 1.0) - 2 * LEFT
    return Grid(inner + 2 * LEFT, inner, inner * 0.4)


@dataclass(frozen=True)
class Theme:
    heading_font: str = look.TEXT_FONT
    font: str = look.HEADING_FONT
    ink: str = look.INK
    paper: str = "FFFFFF"
    quiet: str = look.QUIET
    faint: str = look.FAINT
    accents: tuple[str, ...] = look.SERIES
    link: str = look.ACCENT
    dark: str | None = "accent1"  # which of these is behind the title slide; None: the text colour


def new_deck(theme: Theme, grid: Grid) -> Deck:
    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(grid.width), Inches(HEIGHT)
    for layout in list(deck.slide_layouts):
        if layout.name not in _KEPT:
            deck.slide_layouts.remove(layout)
    _theme(deck, theme)
    master = deck.slide_master
    _text_styles(master.element)
    for shape in master.placeholders:
        _place_common(shape, grid)
    for layout in deck.slide_layouts:
        for shape in list(layout.placeholders):
            _place_common(shape, grid)
        _arrange(layout, theme, grid)
    return deck


def _theme(deck: Deck, theme: Theme) -> None:
    part = deck.slide_master.part.part_related_by(RT.THEME)
    root = etree.fromstring(part.blob)
    colours = root.find(f".//{{{_A}}}clrScheme")
    colours.set("name", "Dobby")
    chosen = dict(zip((f"accent{n}" for n in range(1, 7)), theme.accents, strict=True))
    chosen |= {"dk1": theme.ink, "lt1": theme.paper, "dk2": theme.quiet, "lt2": theme.faint}
    chosen |= {"hlink": theme.link, "folHlink": theme.link}
    for name, value in chosen.items():
        slot = colours.find(f"{{{_A}}}{name}")
        for old in list(slot):
            slot.remove(old)
        etree.SubElement(slot, f"{{{_A}}}srgbClr").set("val", value)
    for kind, font in (("majorFont", theme.heading_font), ("minorFont", theme.font)):
        root.find(f".//{{{_A}}}{kind}/{{{_A}}}latin").set("typeface", font)
    part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)  # noqa: SLF001


def _text_styles(master: Any) -> None:
    title = master.find(f".//{qn('p:titleStyle')}/{qn('a:lvl1pPr')}")
    title.set("algn", "l")
    _letter(title, 30)
    _line_height(title, 95)
    body = master.find(f".//{qn('p:bodyStyle')}")
    for level, (size, indent) in enumerate(_TEXT_LEVELS, start=1):
        style = body.find(qn(f"a:lvl{level}pPr"))
        style.set("marL", str(Inches(indent + 0.3)))
        style.set("indent", str(-Inches(0.3)))
        style.set("algn", "l")
        _letter(style, size)
        _bullet(style)


def _letter(style: Any, size: int) -> None:
    properties = style.find(qn("a:defRPr"))
    properties.set("sz", str(size * 100))
    properties.set("b", "0")


def _line_height(style: Any, percent: int) -> None:
    spacing = etree.Element(qn("a:lnSpc"))
    etree.SubElement(spacing, qn("a:spcPct")).set("val", str(percent * 1000))
    style.insert(0, spacing)


def _bullet(style: Any) -> None:
    """An accent-coloured bullet, and space after a paragraph and not before it."""
    for name in ("a:spcBef", "a:buClr", "a:buFont", "a:buChar"):
        for old in style.findall(qn(name)):
            style.remove(old)
    parts = etree.fromstring(
        f'<x xmlns:a="{_A}"><a:spcBef><a:spcPts val="0"/></a:spcBef>'
        '<a:spcAft><a:spcPts val="700"/></a:spcAft>'
        '<a:buClr><a:schemeClr val="accent1"/></a:buClr>'
        '<a:buFont typeface="Arial"/><a:buChar char="•"/></x>'
    )
    for position, part in enumerate(list(parts)):
        style.insert(position, part)


def _kind(shape: Any) -> str:
    placeholder = shape._element.find(f".//{qn('p:ph')}")  # noqa: SLF001
    return placeholder.get("type", "obj")


def _place_common(shape: Any, grid: Grid) -> None:
    kind = _kind(shape)
    if kind == "dt":
        shape._element.getparent().remove(shape._element)  # noqa: SLF001
    elif kind in grid.footers:
        place(shape, grid.footers[kind])
        _small(shape, right=kind == "sldNum")
    elif kind == "title":
        place(shape, (LEFT, 0.55, grid.inner, 0.95))
        shape.text_frame.vertical_anchor = MSO_ANCHOR.TOP
        no_margins(shape)
    elif kind == "body":
        place(shape, grid.text)
        no_margins(shape)


def _arrange(layout: Any, theme: Theme, grid: Grid) -> None:
    shapes = [each for each in layout.placeholders if _kind(each) not in grid.footers]
    for shape in shapes:
        no_margins(shape)
    if layout.name in (OPENING, SECTION):
        dark = layout.name == OPENING
        _background(
            layout, (theme.dark or "tx1") if dark else "bg2", shaded=dark and theme.dark is not None
        )
        for shape in shapes:
            is_title = _kind(shape) in ("title", "ctrTitle")
            place(shape, grid.opening(title=is_title))
            shape.text_frame.vertical_anchor = MSO_ANCHOR.BOTTOM if is_title else MSO_ANCHOR.TOP
            words = "bg1" if dark else "tx1" if is_title else "tx2"
            _own_style(shape, 40 if is_title else 20, words)
        for shape in layout.placeholders:
            if dark and _kind(shape) in grid.footers:
                _own_style(shape, 10, "bg1")
    elif layout.name == CONTENT:
        place(shapes[1], grid.text)
    elif layout.name == BESIDE:
        place(shapes[1], grid.text_beside)
        place(shapes[2], grid.visual_beside)
        for shape in shapes[1:]:
            _drop_own_sizes(shape)


def place(shape: Any, box: Box) -> None:
    shape.left, shape.top, shape.width, shape.height = (Inches(side) for side in box)


def no_margins(shape: Any) -> None:
    """Words start where charts and tables start."""
    frame = shape.text_frame
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0


def _background(layout: Any, colour: str, *, shaded: bool) -> None:
    content = layout._element.find(qn("p:cSld"))  # noqa: SLF001
    shade = '<a:lumMod val="65000"/>' if shaded else ""
    background = etree.fromstring(
        f'<p:bg xmlns:p="{content.nsmap["p"]}" xmlns:a="{_A}"><p:bgPr><a:solidFill>'
        f'<a:schemeClr val="{colour}">{shade}</a:schemeClr></a:solidFill>'
        "<a:effectLst/></p:bgPr></p:bg>"
    )
    content.insert(0, background)


def _own_style(shape: Any, size: int, colour: str | None) -> None:
    body = shape._element.find(qn("p:txBody"))  # noqa: SLF001
    styles = body.find(qn("a:lstStyle"))
    for old in list(styles):
        styles.remove(old)
    fill = f'<a:solidFill><a:schemeClr val="{colour}"/></a:solidFill>' if colour else ""
    styles.append(
        etree.fromstring(
            f'<a:lvl1pPr xmlns:a="{_A}" marL="0" indent="0" algn="l"><a:buNone/>'
            f'<a:defRPr sz="{size * 100}" b="0" cap="none">{fill}</a:defRPr></a:lvl1pPr>'
        )
    )


def _drop_own_sizes(shape: Any) -> None:
    styles = shape._element.find(f"{qn('p:txBody')}/{qn('a:lstStyle')}")  # noqa: SLF001
    for old in list(styles):
        styles.remove(old)


def _small(shape: Any, *, right: bool) -> None:
    _own_style(shape, 10, "tx2")
    no_margins(shape)
    if right:
        shape._element.find(f".//{qn('a:lvl1pPr')}").set("algn", "r")  # noqa: SLF001
