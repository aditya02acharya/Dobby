"""The look of a presentation: its base, its colours, its letters and its layouts."""

import io
import re
from collections import Counter
from collections.abc import Mapping
from itertools import count
from typing import Any

from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT

from dobby.contract import Letters, Look, LookBox, LookColour, LookLayout
from dobby.deliverables.exports.packages import Package, read_xml, write_package, write_xml

from .colours import SLOTS, theme_colours
from .faces import is_there
from .layouts import Layout, SlideKind, Spot, chosen, read_layouts
from .names import LONGEST_NAME, drop, drop_paths, full, local
from .parts import Rules, cleaned, main_part, relations_of
from .running import company_of, leave_out_others

_KEPT = frozenset({"sldMasterIdLst", "sldSz", "notesSz", "defaultTextStyle"})
_KEPT_FLAGS = frozenset({"firstSlideNum", "rtl"})
_NOT_LOOK = frozenset({"timing", "transition", "custDataLst"})
_OLD_WORDS = frozenset({"ftr", "dt", "hdr"})  # "Apply to all" writes them into the master
_TITLES = frozenset({"title", "ctrTitle"})
_EVERY_SLIDE = re.compile(r"(?:^|/)slide(?:Master|Layout)s/[^/]+\.xml$")
_LONGEST = 120  # letters of what every slide says


def _presentation(root: Any) -> None:
    for node in list(root):
        if local(node) not in _KEPT:
            drop(node)
    for name in list(root.attrib):
        if name not in _KEPT_FLAGS:
            del root.attrib[name]


def _master(root: Any) -> None:
    for node in list(root):
        if local(node) in _NOT_LOOK:
            drop(node)
    for node in list(root.iter(full("p:custDataLst"))):
        drop(node)
    for shape in root.iter(full("p:sp")):
        marked = shape.find(f".//{full('p:ph')}")
        if marked is not None and marked.get("type") in _OLD_WORDS:
            _empty(shape.find(full("p:txBody")))
    drop_paths(root)


def _layout(root: Any) -> None:
    """A slide finds its places by their number, and LibreOffice gives the title and the text the
    same one. No slide of the old file is left that could go by it."""
    _master(root)
    places = [node for node in root.iter(full("p:ph")) if node.get("type") not in _TITLES]
    given = {node.get("idx") for node in places}
    free = (str(number) for number in count(1) if str(number) not in given)
    taken = {"0"}  # a title has none, which means this one
    for node in places:
        if node.get("idx", "0") in taken:
            node.set("idx", next(free))
        taken.add(node.get("idx"))


def _empty(body: Any | None) -> None:
    if body is None:
        return
    for paragraph in body.findall(full("a:p")):
        body.remove(paragraph)
    body.append(body.makeelement(full("a:p")))


def _theme(root: Any) -> None:
    for node in list(root):
        if local(node) == "extLst":
            drop(node)


RULES = Rules(
    main_type="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml",
    follows={
        "main": frozenset({"slideMaster", "theme", "tableStyles"}),
        "slideMaster": frozenset({"slideLayout", "theme", "image"}),
        "slideLayout": frozenset({"slideMaster", "image"}),
        "theme": frozenset({"image"}),
    },
    prune={
        "main": _presentation,
        "slideMaster": _master,
        "slideLayout": _layout,
        "theme": _theme,
    },
)


def read_slides(files: Package) -> tuple[Look, bytes]:
    package = cleaned(_most_used_first(files), RULES)
    drawn = {path: read_xml(each) for path, each in package.items() if _EVERY_SLIDE.search(path)}
    leave_out_others(list(drawn.values()), company_of(files))
    base = write_package(package | {path: write_xml(root) for path, root in drawn.items()})
    deck = Presentation(io.BytesIO(base))
    layouts = read_layouts(deck)
    master = deck.slide_master._element  # noqa: SLF001
    found = chosen(layouts)
    fills = found is not None
    theme = read_xml(deck.slide_master.part.part_related_by(RT.THEME).blob)
    colours = theme_colours(theme)
    usual = found[SlideKind.CONTENT] if found else next(iter(layouts), None)
    title, text = (usual.title, next(iter(usual.bodies), None)) if usual else (None, None)
    look = Look(
        kind="slides",
        way="fill" if fills else "borrow",
        colours=[
            LookColour(name=slot, value=f"#{colours[slot]}")
            for slot in SLOTS[:10]
            if slot in colours
        ],
        heading=letters(theme, (title.face if title else "") or _of_master(master, "titleStyle")),
        body=letters(theme, (text.face if text else "") or _of_master(master, "bodyStyle")),
        ratio=round((deck.slide_width or 1) / (deck.slide_height or 1), 4),
        layouts=[_shown(each) for each in layouts],
        notes=_notes(deck, found),
    )
    return look, base


def _most_used_first(files: Package) -> Package:
    """With several masters, the one that most slides use counts, and is put first."""
    main = main_part(files)
    masters = [each for each in relations_of(files, main) if each.role == "slideMaster"]
    if len(masters) < 2:
        return files
    of_layout = {
        layout.target: master.target
        for master in masters
        for layout in relations_of(files, master.target)
        if layout.role == "slideLayout"
    }
    used = Counter(
        of_layout.get(layout.target, "")
        for slide in relations_of(files, main)
        if slide.role == "slide"
        for layout in relations_of(files, slide.target)
        if layout.role == "slideLayout"
    )
    root = read_xml(files[main])
    listed = root.find(full("p:sldMasterIdLst"))
    if listed is None:
        return files
    targets = {each.id: each.target for each in masters}
    listed[:] = sorted(listed, key=lambda node: -used[targets.get(node.get(full("r:id")), "?")])
    return files | {main: write_xml(root)}


def _of_master(master: Any, style: str) -> str:
    given = master.find(f"{full('p:txStyles')}/{full(f'p:{style}')}//{full('a:latin')}")
    face = given.get("typeface", "") if given is not None else ""
    return face or ("+mj-lt" if style == "titleStyle" else "+mn-lt")


def letters(theme: Any | None, face: str) -> Letters:
    """ "+mj-lt" stands for the typeface that the theme has for headings."""
    if face.startswith("+") and theme is not None:
        kind = "a:majorFont" if face.startswith("+mj") else "a:minorFont"
        named = theme.find(f".//{full(kind)}/{full('a:latin')}")
        face = named.get("typeface", "") if named is not None else ""
    return Letters(face=face[:LONGEST_NAME], installed=is_there(face))


def _shown(layout: Layout) -> LookLayout:
    return LookLayout(
        name=layout.name,
        background=f"#{layout.background}" if layout.background else "",
        boxes=[
            LookBox(role=spot.role, x=box.x, y=box.y, w=box.w, h=box.h)
            for spot in layout.spots
            for box in [spot.box]
        ],
    )


def _notes(deck: Any, found: Mapping[SlideKind, Layout] | None) -> list[str]:
    """What somebody would want to know before the work starts."""
    master = deck.slide_master
    if found is None:
        return ["Its logo and background are not taken over."] if _has_art(master) else []
    said = " · ".join(
        " ".join(shape.text_frame.text.split())
        for shape in master.shapes
        if shape.has_text_frame and not shape.is_placeholder and shape.text_frame.text.strip()
    )
    notes = [f"Every slide will say “{said[:_LONGEST]}”."] if said else []
    if any(each.ink_instead(spot) for each in found.values() for spot in _written(each)):
        notes.append(
            "The text of its layouts can hardly be read on their background, so Dobby writes in "
            "another of its colours."
        )
    return notes


def _written(layout: Layout) -> list[Spot]:
    return [*([layout.title] if layout.title else []), *layout.bodies]


def _has_art(master: Any) -> bool:
    return any(not shape.is_placeholder for shape in master.shapes)
