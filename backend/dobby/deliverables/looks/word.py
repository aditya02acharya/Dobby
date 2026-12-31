"""The look of a Word document: its styles, its page, its header and footer, and nothing else."""

import re
from collections.abc import Iterable, Iterator
from typing import Any

from dobby.contract import Letters, Look, LookColour
from dobby.deliverables.exports.packages import Package, read_xml, write_package, write_xml

from .colours import SLOTS, theme_colours
from .names import drop, drop_paths, full, local
from .parts import Rules, cleaned
from .running import keep_letterhead
from .slides import letters

_KEPT_SETTINGS = frozenset(
    {
        "mirrorMargins",
        "defaultTabStop",
        "autoHyphenation",
        "consecutiveHyphenLimit",
        "hyphenationZone",
        "evenAndOddHeaders",
        "characterSpacingControl",
        "themeFontLang",
        "clrSchemeMapping",
        "decimalSymbol",
        "listSeparator",
    }
)
_AFTER_COMPAT = frozenset({"themeFontLang", "clrSchemeMapping", "decimalSymbol", "listSeparator"})
_KEPT_IN_SECTION = frozenset(
    {"headerReference", "footerReference", "pgSz", "pgMar", "pgBorders", "titlePg", "docGrid"}
)
_CHANGES = frozenset(  # who changed what and when, and what stood there before
    {
        "del",
        "moveFrom",
        "rPrChange",
        "pPrChange",
        "sectPrChange",
        "tblPrChange",
        "tcPrChange",
        "trPrChange",
        "tblGridChange",
        "numberingChange",
        "cellIns",
        "cellDel",
        "cellMerge",
    }
)
_MARKS = frozenset(
    {
        "commentRangeStart",
        "commentRangeEnd",
        "commentReference",
        "bookmarkStart",
        "bookmarkEnd",
        "moveFromRangeStart",
        "moveFromRangeEnd",
        "moveToRangeStart",
        "moveToRangeEnd",
        "permStart",
        "permEnd",
        "proofErr",
        "footnoteReference",
        "endnoteReference",
    }
)
_WRAPPERS = frozenset({"ins", "moveTo", "smartTag", "customXml"})
_FIELDS = frozenset({"PAGE", "NUMPAGES", "SECTION", "SECTIONPAGES"})  # the others show the old file
_WORD = re.compile(r"[A-Z=]+", re.IGNORECASE)
_A4 = {"w": "11906", "h": "16838"}  # twentieths of a point
_MARGINS = dict.fromkeys(("top", "right", "bottom", "left"), "1418") | dict.fromkeys(
    ("header", "footer"), "709"
)
_RUNNING = re.compile(r"(?:^|/)(?:header|footer)\d*\.xml$")
_NEUTRAL = 24  # between the strongest and the weakest part of a grey
_LONGEST = 120


def _document(root: Any) -> None:
    """An empty page with the margins, the header and the footer of the old one."""
    body = root.find(full("w:body"))
    found = _section(body)
    section = found if found is not None else body.makeelement(full("w:sectPr"))
    for name, usual in (("w:pgMar", _MARGINS), ("w:pgSz", _A4)):
        if section.find(full(name)) is None:
            made = section.makeelement(full(name), {full(f"w:{k}"): v for k, v in usual.items()})
            references = [node for node in section if "Reference" in local(node)]
            section.insert(len(references), made)
    body[:] = [section]


def _section(body: Any) -> Any | None:
    """The last upright one. A section without its own header has that of the one before."""
    inherited: dict[tuple[str, str | None], Any] = {}
    found = None
    for each in body.iter(full("w:sectPr")):
        for node in list(each):
            if local(node) not in _KEPT_IN_SECTION:
                drop(node)
        own = {(local(n), n.get(full("w:type"))): n for n in each if "Reference" in local(n)}
        inherited |= own
        size = each.find(full("w:pgSz"))
        lies = size is not None and size.get(full("w:orient")) == "landscape"
        if found is None or not lies:
            found = each
            rest = [node for node in each if "Reference" not in local(node)]
            found[:] = [*inherited.values(), *rest]
    return found


def _settings(root: Any) -> None:
    for node in list(root):
        if local(node) not in _KEPT_SETTINGS:
            drop(node)
    # Without it Word opens a document in the way of Word 2007.
    compatible = root.makeelement(full("w:compat"))
    mode = compatible.makeelement(full("w:compatSetting"))
    for name, value in (
        ("name", "compatibilityMode"),
        ("uri", "http://schemas.microsoft.com/office/word"),
        ("val", "15"),
    ):
        mode.set(full(f"w:{name}"), value)
    compatible.append(mode)
    later = next((node for node in root if local(node) in _AFTER_COMPAT), None)
    if later is None:
        root.append(compatible)
    else:
        later.addprevious(compatible)


def _running(root: Any) -> None:
    """A header or footer, without traces of who worked on it and of the file it was in."""
    _plain(root)
    for node in list(root.iter(full("w:sdt"))):
        bound = node.find(f"{full('w:sdtPr')}/{full('w:dataBinding')}") is not None
        content = node.find(full("w:sdtContent"))
        if bound and content is not None:  # the paragraph stays: a cell without one is damage
            for run in list(content.iter(full("w:r"))):
                drop(run)
        for child in list(content) if content is not None else []:
            node.addprevious(child)
        drop(node)
    for node in list(root.iter(full("w:fldSimple"))):
        if not _stays(node.get(full("w:instr"), "")):
            drop(node)
    for runs, instruction in list(_fields(root)):
        if not _stays(instruction):
            for run in runs:
                drop(run)
    drop_paths(root)


def _plain(root: Any) -> None:
    for node in list(root.iter()):
        if local(node) in _CHANGES | _MARKS:
            drop(node)
        elif local(node) in _WRAPPERS:
            for child in list(node):
                node.addprevious(child)
            drop(node)


def _fields(root: Any) -> Iterator[tuple[list[Any], str]]:
    """Runs that belong to one field, with what it does: "PAGE", or "AUTHOR" of the old file."""
    depth, runs, instruction = 0, [], ""
    for run in root.iter(full("w:r")):
        kinds = [node.get(full("w:fldCharType")) for node in run.iter(full("w:fldChar"))]
        depth += kinds.count("begin")
        if depth:
            runs.append(run)
            instruction += "".join(node.text or "" for node in run.iter(full("w:instrText")))
        depth -= kinds.count("end")
        if runs and depth <= 0:
            yield runs, instruction
            depth, runs, instruction = 0, [], ""


def _stays(instruction: str) -> bool:
    named = _WORD.search(instruction)
    return named is not None and named.group().upper() in _FIELDS


RULES = Rules(
    main_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml",
    follows={
        "main": frozenset(
            {"styles", "numbering", "settings", "fontTable", "theme", "header", "footer"}
        ),
        "header": frozenset({"image"}),
        "footer": frozenset({"image"}),
        "numbering": frozenset({"image"}),
        "theme": frozenset({"image"}),
    },
    prune={
        "main": _document,
        "settings": _settings,
        "header": _running,
        "footer": _running,
        "styles": _plain,
        "numbering": _plain,
    },
)


def read_word(files: Package) -> tuple[Look, bytes]:
    package = cleaned(files, RULES)
    company = _company(files)
    for path, content in package.items():
        if _RUNNING.search(path):
            root = read_xml(content)
            keep_letterhead(root, company)
            package[path] = write_xml(root)
    roots = {path: read_xml(content) for path, content in package.items() if path.endswith(".xml")}
    theme = next((root for root in roots.values() if local(root) == "theme"), None)
    styles = _Styles(next((root for root in roots.values() if local(root) == "styles"), None))
    colours = theme_colours(theme) if theme is not None else {}
    size = next(root for root in roots.values() if local(root) == "document").find(
        f".//{full('w:pgSz')}"
    )
    width, height = (int(size.get(full(f"w:{side}"), "1")) for side in "wh")
    look = Look(
        kind="word",
        way="fill",
        colours=[
            *(LookColour(name=name, value=f"#{value}") for name, value in styles.colours()),
            *(
                LookColour(name=slot, value=f"#{colours[slot]}")
                for slot in SLOTS[:10]
                if slot in colours
            ),
        ],
        heading=_letters(theme, styles, "heading 1"),
        body=_letters(theme, styles, "normal"),
        ratio=round(width / max(height, 1), 4),
        notes=_notes(roots.values()),
    )
    return look, write_package(package)


def _company(files: Package) -> str:
    """As Word keeps it from whoever the program is registered to."""
    properties = files.get("docProps/app.xml")
    root = read_xml(properties) if properties else ()
    return next((node.text or "" for node in root if local(node) == "Company"), "")


def _notes(roots: Iterable[Any]) -> list[str]:
    said = [each for root in roots if local(root) in ("hdr", "ftr") for each in _said(root)]
    shown = " · ".join(dict.fromkeys(said))
    return [f"Every page will say “{shown[:_LONGEST]}”."] if shown else []


def _said(root: Any) -> Iterator[str]:
    counted = {run for runs, _ in _fields(root) for run in runs}  # page numbers
    counted |= {run for field in root.iter(full("w:fldSimple")) for run in field}
    for paragraph in root.iter(full("w:p")):
        runs = [run for run in paragraph.iter(full("w:r")) if run not in counted]
        words = "".join(node.text or "" for run in runs for node in run.iter(full("w:t")))
        if words.strip():
            yield " ".join(words.split())
    for node in root.iter():  # letters across the page, such as "DRAFT"
        if local(node) == "textpath" and node.get("string", "").strip():
            yield node.get("string").strip()


def _letters(theme: Any | None, styles: _Styles, name: str) -> Letters:
    return letters(theme, styles.face(name) or "Times New Roman")  # what Word takes then


class _Styles:
    def __init__(self, root: Any | None) -> None:
        listed = root.findall(full("w:style")) if root is not None else []
        self._by_id = {each.get(full("w:styleId")): each for each in listed}
        self._by_name = {
            named.get(full("w:val"), "").casefold(): each
            for each in listed
            if (named := each.find(full("w:name"))) is not None
        }
        self._usual = root.find(full("w:docDefaults")) if root is not None else None

    def face(self, name: str) -> str:
        """ "+mn-lt" where it is left to the theme."""
        for style in self._line_of(name):
            fonts = style.find(f".//{full('w:rFonts')}")
            if fonts is None:
                continue
            if given := fonts.get(full("w:asciiTheme"), ""):
                return "+mj-lt" if given.startswith("major") else "+mn-lt"
            if face := fonts.get(full("w:ascii"), ""):
                return str(face)
        return ""

    def colours(self) -> list[tuple[str, str]]:
        """Those that headings have, which often are not in the theme."""
        found: dict[str, str] = {}
        for name in ("title", "heading 1", "heading 2", "heading 3"):
            for style in self._line_of(name):
                node = style.find(f"{full('w:rPr')}/{full('w:color')}")
                if node is not None:
                    value = node.get(full("w:val"), "").upper()
                    if _is_colour(value) and value not in found.values():
                        found[name] = value
                    break
        return list(found.items())

    def _line_of(self, name: str) -> Iterator[Any]:
        """The style and those it is based on, then what the document has without any."""
        style, seen = self._by_name.get(name), set()
        while style is not None and id(style) not in seen:
            seen.add(id(style))
            yield style
            based = style.find(full("w:basedOn"))
            style = self._by_id.get(based.get(full("w:val"))) if based is not None else None
        if self._usual is not None:
            yield self._usual


def _is_colour(value: str) -> bool:
    if not re.fullmatch(r"[0-9A-F]{6}", value):
        return False
    levels = [int(value[at : at + 2], 16) for at in (0, 2, 4)]
    return max(levels) - min(levels) > _NEUTRAL
