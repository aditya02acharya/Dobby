"""Takes from an Office file only what its look needs, and writes everything else anew.

It goes by a list of what may stay. A list of what must go would miss something: notes, comments,
macros, old names, a picture that is fetched from somewhere. An element that points to a part that
does not stay goes with it, because PowerPoint and Word offer to repair a file with loose ends.
"""

import html
import posixpath
import re
from collections import deque
from collections.abc import Callable, Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from typing import Any
from urllib.parse import unquote
from xml.sax.saxutils import escape, quoteattr

from dobby.core.errors import Invalid
from dobby.deliverables.exports.packages import Package, read_xml, write_xml

from .names import A, R, drop, local
from .pictures import plain_picture

_RELATIONS = "http://schemas.openxmlformats.org/package/2006/relationships"
_TYPES = "http://schemas.openxmlformats.org/package/2006/content-types"
_DOCUMENT = "http://schemas.openxmlformats.org/officeDocument/2006"
_OFFICE = f"{_DOCUMENT}/relationships"
_CORE = f"{_RELATIONS}/metadata/core-properties"
_CORE_NAMES = "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
_CORE_TYPE = "application/vnd.openxmlformats-package.core-properties+xml"
_CUSTOM_TYPE = "application/vnd.openxmlformats-officedocument.custom-properties+xml"
_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_WEB = ("http://", "https://", "mailto:")
_LABEL = "MSIP_Label_"  # Microsoft's sensitivity label: the company wants it on every copy

# Where a reference stands decides how much goes with it: only the link, or the picture it fills.
_ONLY_ITSELF = frozenset({"hlinkClick", "hlinkHover", "hlinkMouseOver", "snd"})
_HOLDERS = frozenset(
    {"pic", "graphicFrame", "drawing", "pict", "object", "ext", "buBlip", "control", "custData"}
)

type Prune = Callable[[Any], None]


@dataclass(frozen=True)
class Rules:
    """For one kind of file, by the role that a part plays: the last word of its relation."""

    main_type: str
    follows: Mapping[str, AbstractSet[str]]  # role of a part to the roles that may stay with it
    prune: Mapping[str, Prune]  # takes out of a part what is not look


@dataclass(frozen=True)
class Relation:
    id: str
    type: str
    target: str  # path of a part, or an address
    outside: bool

    @property
    def role(self) -> str:
        return self.type.rpartition("/")[2]


@dataclass(frozen=True)
class _Kept:
    content: bytes
    relations: list[Relation]


def relations_of(files: Package, path: str) -> list[Relation]:
    """What a part points to. An empty path stands for the file as a whole."""
    folder, name = posixpath.split(path)
    listed = files.get(posixpath.join(folder, "_rels", f"{name}.rels"))
    if listed is None:
        return []
    found = []
    for node in read_xml(listed):
        if local(node) != "Relationship":
            continue
        outside = node.get("TargetMode") == "External"
        target = node.get("Target", "")
        if not outside:
            target = posixpath.normpath(posixpath.join("/", folder, unquote(target))).lstrip("/")
        found.append(Relation(node.get("Id", ""), node.get("Type", ""), target, outside))
    return found


def main_part(files: Package) -> str:
    for relation in relations_of(files, ""):
        if relation.role == "officeDocument" and relation.target in files:
            return relation.target
    raise Invalid("This file is damaged: it has no main part.")


def cleaned(files: Package, rules: Rules) -> Package:
    """A complete file, with no words but those of its masters, or of its header and footer."""
    main = main_part(files)
    kept: dict[str, _Kept] = {}
    waiting = deque([(main, "main")])
    while waiting:
        path, role = waiting.popleft()
        if path in kept:
            continue
        kept[path] = _kept(files, path, role, rules)
        waiting += [(each.target, each.role) for each in kept[path].relations if not each.outside]
    labels = _labels(files)
    return _written(kept, main, rules.main_type, _content_types(files), labels)


def _kept(files: Package, path: str, role: str, rules: Rules) -> _Kept:
    if role == "image":
        return _Kept(plain_picture(files[path]) or b"", [])
    allowed = rules.follows.get(role, frozenset())
    relations = {
        each.id: each
        for each in relations_of(files, path)
        if (each.role == "hyperlink" and each.outside and each.target.startswith(_WEB))
        or (each.role in allowed and _may_stay(files, each))
    }
    root = read_xml(files[path])
    for node in list(root.iter()):
        if not isinstance(node.tag, str):  # a comment, or an instruction to a program
            drop(node)
    if role in rules.prune:
        rules.prune[role](root)
    used = _without_loose_ends(root, relations.keys())
    # Pictures and links stand somewhere in the part. The others are found by their kind alone.
    stay = [e for e in relations.values() if e.id in used or e.role not in ("image", "hyperlink")]
    return _Kept(write_xml(root), stay)


def _may_stay(files: Package, relation: Relation) -> bool:
    if relation.outside or relation.target not in files:
        return False
    return relation.role != "image" or plain_picture(files[relation.target]) is not None


# --- references -------------------------------------------------------------------------------


def references(root: Any) -> list[tuple[Any, str, str]]:
    """Each element that names a relation, with the attribute and the id in it."""
    return [
        (node, name, value)
        for node in root.iter()
        if isinstance(node.tag, str)
        for name, value in node.attrib.items()
        if value and (name.startswith(f"{{{R}}}") or name.endswith("office}relid"))
    ]


_CONTROLS = re.compile(r"[\x00-\x1f]")  # programs pass over them in an address
_WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_ON_THIS_COMPUTER = re.compile(
    r"(?i)(?![a-z][a-z0-9+.-]+:|//)"  # a path, also C:/ with its drive
    r"|file:///(?!/)"  # with a fourth stroke it is another computer in the network
)


# Functions of Excel that ask an address, with the first words in quotes, which are its beginning.
_ASKING = re.compile(r'(?i)\b(?:WEBSERVICE|IMAGE)\s*\((?:[^"]*"([^"]*))?')
_FORMULA = re.compile(rb"<(?:\w+:)?f(?:\s[^>]*)?>([^<]*)<")
_WEB_QUERY = re.compile(rb"""<(?:\w+:)?webPr\s[^>]*\burl\s*=\s*["']([^"']*)""")
# Fields of Word that put something from elsewhere into the text. The address may be in quotes.
_INCLUDING = re.compile(r"""(?i)\bINCLUDE(?:PICTURE|TEXT)\b(?:\s+([^\\\s"]+)|[^"]*"([^"]*))""")


def loaded_from_elsewhere(files: Package) -> list[str]:
    """Addresses that Office asks when it opens the file: linked pictures, templates and data, also
    from formulas and fields. The links that a reader follows are not among them. Many files name
    the template on the computer they were written on, and that tells nobody anything."""
    found = [
        each.target
        for owner in map(_owner, files)
        if owner is not None
        for each in relations_of(files, owner)
        if each.outside and each.role != "hyperlink"
    ]
    found = [
        target
        for target in [*found, *_asked_in_fields(files)]
        if not _ON_THIS_COMPUTER.match(_CONTROLS.sub("", target).strip().replace("\\", "/"))
    ]
    return list(dict.fromkeys([*found, *_asked_in_formulas(files)]))


def _asked_in_formulas(files: Package) -> list[str]:
    """One whose address is only put together in the sheet is named as it stands."""
    found = []
    for path, content in files.items():
        if path.startswith("xl/") and path.endswith(".xml"):
            found += [
                html.unescape(url.decode("utf-8", "replace")) for url in _WEB_QUERY.findall(content)
            ]
            for formula in _FORMULA.findall(content):
                if b"(" in formula:
                    text = html.unescape(formula.decode("utf-8", "replace"))
                    found += [each[1] or f"={text}" for each in _ASKING.finditer(text)]
    return found


def _asked_in_fields(files: Package) -> list[str]:
    """Word cuts the instruction of a field into pieces as it likes."""
    found = []
    for path, content in files.items():
        if path.startswith("word/") and path.endswith(".xml") and b"instr" in content:
            root = read_xml(content)
            said = "".join(
                node.text or ""
                if node.tag == f"{_WORD}instrText"
                else f" {node.get(f'{_WORD}instr')} "
                for node in root.iter(f"{_WORD}instrText", f"{_WORD}fldSimple")
            )
            fields = _INCLUDING.findall(said)
            found += [(bare or quoted).replace("\\\\", "\\") for bare, quoted in fields]
    return found


def _owner(path: str) -> str | None:
    """The part whose relations are listed at `path`; empty for the file as a whole."""
    folder, name = posixpath.split(path)
    if not folder.endswith("_rels") or not name.endswith(".rels"):
        return None
    owner = posixpath.join(folder.removesuffix("_rels"), name.removesuffix(".rels"))
    return owner.strip("/")


def loose_ends(files: Package) -> list[str]:
    """What the parts of a file point to that is not in it. Office offers to repair such a file."""
    found = []
    for path in files:
        owner = _owner(path)
        if owner is not None:
            found += [
                each.target
                for each in relations_of(files, owner)
                if not each.outside
                and "#" not in each.target
                and posixpath.basename(each.target) != "NULL"  # PowerPoint writes it for no picture
                and each.target not in files
            ]
        elif path.endswith(".xml") and "/" in path and not path.startswith("customXml/"):
            known = {each.id for each in relations_of(files, path)}
            root = read_xml(files[path])
            found += [f"{used} in {path}" for _, _, used in references(root) if used not in known]
    return list(dict.fromkeys(found))


def _without_loose_ends(root: Any, known: AbstractSet[str]) -> set[str]:
    """Returns the ids that are still in use."""
    for node, name, value in references(root):
        if value not in known:
            del node.attrib[name]
            others = {node.get(each) for each in node.attrib if each.startswith(f"{{{R}}}")}
            if not others & known:
                _remove(node)
    return {value for _, _, value in references(root)}


def _remove(node: Any) -> None:
    if local(node) in _ONLY_ITSELF:
        drop(node)
        return
    if local(node) == "hyperlink":  # Word puts the words inside
        for child in list(node):
            node.addprevious(child)
        drop(node)
        return
    for each in (node, *node.iterancestors()):
        if each.tag == f"{{{A}}}blipFill":  # a shape or background that a picture filled
            each.addnext(each.makeelement(f"{{{A}}}noFill"))
            drop(each)
            return
        if local(each) in _HOLDERS and each.getparent() is not None:
            drop(each)
            return
    drop(node)


# --- the new file -----------------------------------------------------------------------------


def _content_types(files: Package) -> dict[str, str]:
    root = read_xml(files.get("[Content_Types].xml", b"<Types/>"))
    by_ending = {
        node.get("Extension", "").lower(): node.get("ContentType", "")
        for node in root
        if local(node) == "Default"
    }
    by_part = {
        node.get("PartName", "").lstrip("/"): node.get("ContentType", "")
        for node in root
        if local(node) == "Override"
    }
    return {
        path: by_part.get(path) or by_ending.get(path.rpartition(".")[2].lower(), "")
        for path in files
    }


def _labels(files: Package) -> str:
    """The properties that make up a label, without the name of whoever set it."""
    for relation in relations_of(files, ""):
        if relation.role != "custom-properties" or relation.target not in files:
            continue
        properties = []
        for node in read_xml(files[relation.target]):
            name = str(node.get("name", ""))
            if name.startswith(_LABEL) and not name.endswith("_Owner"):
                properties.append(
                    f'<property fmtid="{{D5CDD505-2E9C-101B-9397-08002B2CF9AE}}" '
                    f'pid="{len(properties) + 2}" name={quoteattr(name)}>'
                    f"<vt:lpwstr>{escape(''.join(node.itertext()))}</vt:lpwstr></property>"
                )
        if properties:
            return (
                f'{_HEAD}<Properties xmlns="{_DOCUMENT}/custom-properties" '
                f'xmlns:vt="{_DOCUMENT}/docPropsVTypes">{"".join(properties)}</Properties>'
            )
    return ""


def _written(
    kept: Mapping[str, _Kept], main: str, main_type: str, types: Mapping[str, str], labels: str
) -> Package:
    overrides = {path: main_type if path == main else types[path] for path in kept}
    overrides["docProps/core.xml"] = _CORE_TYPE
    links = [Relation("rId1", f"{_OFFICE}/officeDocument", main, False)]
    links.append(Relation("rId2", _CORE, "docProps/core.xml", False))
    package: Package = {"docProps/core.xml": _core().encode()}
    if labels:
        package["docProps/custom.xml"] = labels.encode()
        overrides["docProps/custom.xml"] = _CUSTOM_TYPE
        links.append(Relation("rId3", f"{_OFFICE}/custom-properties", "docProps/custom.xml", False))
    for path, part in kept.items():
        package[path] = part.content
        if part.relations:
            folder, name = posixpath.split(path)
            place = posixpath.join(folder, "_rels", f"{name}.rels")
            package[place] = _relations(part.relations, folder).encode()
    listed = "".join(
        f"<Override PartName={quoteattr(f'/{path}')} ContentType={quoteattr(kind)}/>"
        for path, kind in overrides.items()
    )
    head = (
        f'{_HEAD}<Types xmlns="{_TYPES}"><Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        f'<Default Extension="xml" ContentType="application/xml"/>{listed}</Types>'
    )
    return {
        "[Content_Types].xml": head.encode(),
        "_rels/.rels": _relations(links, "").encode(),
        **package,
    }


def _relations(relations: list[Relation], folder: str) -> str:
    def written(each: Relation) -> str:
        target = each.target if each.outside else posixpath.relpath(each.target, folder or ".")
        mode = ' TargetMode="External"' if each.outside else ""
        return (
            f"<Relationship Id={quoteattr(each.id)} Type={quoteattr(each.type)} "
            f"Target={quoteattr(target)}{mode}/>"
        )

    listed = "".join(map(written, relations))
    return f'{_HEAD}<Relationships xmlns="{_RELATIONS}">{listed}</Relationships>'


def _core() -> str:
    """The writer fills in the title and the times."""
    return (
        f'{_HEAD}<cp:coreProperties xmlns:cp="{_CORE_NAMES}" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><dc:creator>Dobby</dc:creator>'
        "</cp:coreProperties>"
    )
