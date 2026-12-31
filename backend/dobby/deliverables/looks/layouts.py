"""Which layout of a presentation is for what.

It goes by the kind, size and place of the placeholders and never by names, which are in any
language and often wrong. All lengths are shares of the slide, from 0 to 1.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from lxml import etree  # ty: ignore[missing-module-member] (it is compiled)
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.presentation import Presentation as Deck

from dobby.deliverables.exports.shades import contrast

from .colours import Scheme, theme_colours
from .names import LONGEST_NAME, full, local

_TITLES = frozenset({"title", "ctrTitle"})
_TEXTS = frozenset({"body", "obj", "subTitle"})
_VISUALS = frozenset({"pic", "chart", "tbl", "dgm", "media", "clipArt"})
_FOOTERS = frozenset({"ftr", "sldNum", "dt"})
_ROLES = {
    **dict.fromkeys(_TITLES, "title"),
    **dict.fromkeys(_TEXTS, "body"),
    **dict.fromkeys(_VISUALS, "picture"),
    **dict.fromkeys(_FOOTERS, "footer"),
}
_LARGE, _TALL = 0.12, 0.2  # area and height that a text of several points needs
_MOST_LAYOUTS = 60
_FEWEST = 3  # with a title and a text: below that, the template says too little to follow it
_USUAL_SIZE = 18.0
_LEAST_CONTRAST = 3.0  # WCAG 2 for large text


class SlideKind(StrEnum):
    OPENING = "opening"
    CONTENT = "content"
    SECTION = "section"
    BESIDE = "beside"
    TITLE_ONLY = "title_only"


@dataclass(frozen=True)
class Box:
    x: float
    y: float
    w: float
    h: float

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h

    @property
    def area(self) -> float:
        return self.w * self.h

    def shares_width_with(self, other: Box) -> bool:
        return min(self.right, other.right) - max(self.x, other.x) > 0.02

    def shares_height_with(self, other: Box) -> bool:
        return min(self.bottom, other.bottom) - max(self.y, other.y) > 0.6 * min(self.h, other.h)


@dataclass(frozen=True)
class Spot:
    """A placeholder: where it is, and how words in it look unless they say otherwise."""

    idx: int
    type: str  # as in the file: "ctrTitle"
    box: Box
    size: float  # points
    colour: str  # "0B3C49", or empty when it cannot be told
    face: str  # "Georgia", or "+mn-lt" for that of the theme; empty when it does not say
    line: float  # height of a line, as a share of the size of a line set solid
    gap: float  # points between two paragraphs
    without_bullets: frozenset[int]  # levels, counted from 0
    is_filled: bool  # it has a ground of its own, so its colour says nothing about the slide's

    @property
    def role(self) -> str:
        return _ROLES[self.type]

    @property
    def is_large(self) -> bool:
        return self.box.area >= _LARGE and self.box.h >= _TALL


@dataclass(frozen=True)
class Layout:
    layout: Any
    name: str
    background: str  # empty when it is a picture or a gradient
    spots: tuple[Spot, ...]
    scheme: Scheme

    @property
    def title(self) -> Spot | None:
        return next((spot for spot in self.spots if spot.role == "title"), None)

    @property
    def bodies(self) -> list[Spot]:
        """The largest first."""
        found = [spot for spot in self.spots if spot.role == "body"]
        return sorted(found, key=lambda spot: -spot.box.area)

    @property
    def visuals(self) -> list[Spot]:
        return [spot for spot in self.spots if spot.role == "picture"]

    def ink_instead(self, spot: Spot) -> str | None:
        """A colour of the theme for a place whose own cannot be read: people who paint a dark
        background often colour their words on each slide, and leave the layout as it was."""
        if spot.is_filled or not self.background or not spot.colour:
            return None
        if contrast(spot.colour, self.background) >= _LEAST_CONTRAST:
            return None
        inks = [self.scheme.named(name) for name in ("tx1", "bg1", "tx2", "bg2")]
        best = max(filter(None, inks), key=lambda ink: contrast(ink, self.background))
        return best if contrast(best, self.background) >= _LEAST_CONTRAST else None


def read_layouts(deck: Deck) -> list[Layout]:
    """Those of the first master, which is the one that most slides used."""
    master = deck.slide_master
    colours = theme_colours(etree.fromstring(master.part.part_related_by(RT.THEME).blob))
    size = (deck.slide_width or 1, deck.slide_height or 1)
    return [_layout(each, colours, size) for each in list(master.slide_layouts)[:_MOST_LAYOUTS]]


def _scheme(layout: Any, colours: dict[str, str]) -> Scheme:
    master = layout.slide_master._element  # noqa: SLF001
    own = layout._element.find(f"{full('p:clrMapOvr')}/{full('a:overrideClrMapping')}")  # noqa: SLF001
    return Scheme(colours, own if own is not None else master.find(full("p:clrMap")))


def chosen(layouts: Sequence[Layout]) -> dict[SlideKind, Layout] | None:
    """A layout for each kind of slide. None when the template has too few to follow."""
    usable = [each for each in layouts if each.title is not None]
    content = _content(usable)
    if content is None or sum(bool(each.bodies) for each in usable) < _FEWEST:
        return None
    bare = [each for each in usable if not each.bodies and not each.visuals]
    title_only = next((each for each in bare if not _is_lower(each)), content)
    opening = _opening(usable) or content
    sections = [
        each
        for each in usable
        if each is not opening and _is_lower(each) and not _holds_much(each) and not each.visuals
    ]
    return {
        SlideKind.OPENING: opening,
        SlideKind.CONTENT: content,
        SlideKind.SECTION: next(iter(sections), title_only),
        SlideKind.BESIDE: _beside(usable) or content,
        SlideKind.TITLE_ONLY: title_only,
    }


def _content(layouts: Sequence[Layout]) -> Layout | None:
    """A title and one large text."""
    fitting = [
        each
        for each in layouts
        if len([spot for spot in each.bodies if spot.is_large]) == 1
        and not any(spot.box.area > 0.03 for spot in each.visuals)
        and _stands_above(each, each.bodies[0])
    ]
    return max(fitting, key=lambda each: each.bodies[0].box.area, default=None)


def _opening(layouts: Sequence[Layout]) -> Layout | None:
    first = [each for each in layouts if each.title and each.title.type == "ctrTitle"]
    lower = [each for each in layouts if _is_lower(each) and not _holds_much(each)]
    return max(first or lower, key=lambda each: bool(each.bodies), default=None)


def _beside(layouts: Sequence[Layout]) -> Layout | None:
    """A title above two places of about the same height, one of them for text."""
    fitting = [each for each in layouts if beside_places(each)]
    return min(fitting, key=lambda each: len(each.spots), default=None)


def beside_places(layout: Layout) -> tuple[Spot, Spot] | None:
    """Where the words go, and where what they stand beside."""
    large = [spot for spot in (*layout.bodies, *layout.visuals) if spot.is_large]
    if len(large) != 2:
        return None
    one, other = sorted(large, key=lambda spot: spot.box.x)
    level = one.box.shares_height_with(other.box) and not one.box.shares_width_with(other.box)
    if not level or not all(_stands_above(layout, spot) for spot in (one, other)):
        return None
    return (one, other) if one.role == "body" else (other, one)


def _stands_above(layout: Layout, spot: Spot) -> bool:
    title = layout.title
    return (
        title is not None
        and title.box.y + title.box.h / 2 < spot.box.y
        and title.box.shares_width_with(spot.box)
    )


def _is_lower(layout: Layout) -> bool:
    """The title stands where the eye rests, so the slide is about nothing else."""
    title = layout.title
    return title is not None and title.box.y + title.box.h / 2 > 0.3


def _holds_much(layout: Layout) -> bool:
    return any(spot.is_large and spot.box.area > 0.25 for spot in layout.bodies)


# --- one layout -------------------------------------------------------------------------------


def _layout(layout: Any, colours: dict[str, str], size: tuple[int, int]) -> Layout:
    scheme = _scheme(layout, colours)
    spots = [_spot(shape, layout.slide_master, scheme, size) for shape in layout.placeholders]
    background = _background(layout._element, scheme)  # noqa: SLF001
    if background is None:
        background = _background(layout.slide_master._element, scheme) or ""  # noqa: SLF001
    name = " ".join(layout.name.split())[:LONGEST_NAME]
    return Layout(layout, name, background, tuple(spot for spot in spots if spot), scheme)


def _background(slide: Any, scheme: Scheme) -> str | None:
    """None when this slide leaves it to its master."""
    ground = slide.find(f"{full('p:cSld')}/{full('p:bg')}")
    if ground is None:
        return None
    reference = ground.find(full("p:bgRef"))
    if reference is not None:
        plain = reference.get("idx") in ("0", "1001")  # beyond that it may be a gradient
        return scheme.colour(reference[0]) if plain and len(reference) else ""
    return scheme.fill(ground.find(full("p:bgPr")))


def _spot(shape: Any, master: Any, scheme: Scheme, size: tuple[int, int]) -> Spot | None:
    marked = shape._element.find(f".//{full('p:ph')}")  # noqa: SLF001
    kind = marked.get("type", "obj")
    if kind not in _ROLES or marked.get("orient") == "vert" or shape.width is None:
        return None
    width, height = size
    box = Box(shape.left / width, shape.top / height, shape.width / width, shape.height / height)
    styles = _styles(shape, kind, master)
    return Spot(
        idx=int(marked.get("idx", "0")),
        type=kind,
        box=box,
        size=_first(int(s.get("sz")) / 100 for s in _letters(styles) if s.get("sz")) or _USUAL_SIZE,
        colour=_first(scheme.fill(s) for s in _letters(styles)) or scheme.named("tx1"),
        face=_first(_face(letters) for letters in _letters(styles)) or "",
        line=_first(_line_height(style) for style in styles) or 1.0,
        gap=_gap(styles),
        without_bullets=frozenset(n for n in range(4) if not _has_bullet(shape, kind, master, n)),
        is_filled=any(
            shape._element.find(f"{full('p:spPr')}/{full(fill)}") is not None  # noqa: SLF001
            for fill in ("a:solidFill", "a:gradFill", "a:blipFill")
        ),
    )


def _has_bullet(shape: Any, kind: str, master: Any, level: int) -> bool:
    for style in _styles(shape, kind, master, level):
        for node in style:
            if local(node) in ("buNone", "buChar", "buAutoNum", "buBlip"):
                return local(node) != "buNone"
    return False


def _styles(shape: Any, kind: str, master: Any, level: int = 0) -> list[Any]:
    """Those of one level, the closest first."""
    if kind in _FOOTERS:
        own, same = "otherStyle", kind
    else:
        own, same = ("titleStyle", "title") if kind in _TITLES else ("bodyStyle", "body")
    holders = [shape._element.find(f"{full('p:txBody')}/{full('a:lstStyle')}")]  # noqa: SLF001
    holders += [
        each._element.find(f"{full('p:txBody')}/{full('a:lstStyle')}")  # noqa: SLF001
        for each in master.placeholders
        if each._element.find(f".//{full('p:ph')}").get("type", "obj") == same  # noqa: SLF001
    ]
    holders.append(master._element.find(f"{full('p:txStyles')}/{full(f'p:{own}')}"))  # noqa: SLF001
    found = [each.find(full(f"a:lvl{level + 1}pPr")) for each in holders if each is not None]
    return [each for each in found if each is not None]


def _letters(styles: Sequence[Any]) -> list[Any]:
    found = [style.find(full("a:defRPr")) for style in styles]
    return [each for each in found if each is not None]


def _face(letters: Any) -> str:
    named = letters.find(full("a:latin"))
    return named.get("typeface", "") if named is not None else ""


def _first(found: Any) -> Any:
    return next((each for each in found if each), None)


def _line_height(style: Any) -> float | None:
    share = style.find(f"{full('a:lnSpc')}/{full('a:spcPct')}")
    return _percent(share.get("val", "")) if share is not None else None


def _gap(styles: Sequence[Any]) -> float:
    """Before and after a paragraph, where it is given in points; a share counts from 18."""
    total = 0.0
    for name in ("a:spcBef", "a:spcAft"):
        given = next((each for s in styles if (each := s.find(full(name))) is not None), None)
        for node in given if given is not None else ():
            is_points = node.tag == full("a:spcPts")
            value = node.get("val", "0")
            total += int(value) / 100 if is_points else _percent(value) * _USUAL_SIZE
    return total


def _percent(value: str) -> float:
    """ "90000" and "90%" are the same."""
    return float(value[:-1]) / 100 if value.endswith("%") else int(value) / 100_000
