"""Everything that a presentation or a Word document says apart from its look, down to its notes,
comments and properties. It is what must not turn up again in something built on that look.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from dobby.core.errors import Invalid
from dobby.deliverables.exports.packages import Package, read_xml

from .names import local

_LOOK = re.compile(
    r"(?:^|/)(?:slideMasters?|slideLayouts?|theme|media)/|^\[Content_Types\]|\.rels$"
    r"|^word/(?:styles\w*|numbering|settings|webSettings|fontTable|header\d*|footer\d*)\.xml$"
    r"|^ppt/(?:tableStyles|presProps|viewProps)\.xml$"
)
_APP = "docProps/app.xml"
_NAMED_BY = frozenset({"creator", "lastModifiedBy", "Manager"})
_LETTERS = frozenset({"t", "delText"})
_SAID = frozenset({"descr", "title", "string"})  # attributes: what a picture shows or draws


@dataclass
class Words:
    passages: list[str] = field(default_factory=list)
    names: list[str] = field(default_factory=list)  # who wrote it


def words_apart_from_look(files: Package) -> Words:
    found = Words()
    for path, content in files.items():
        if path.endswith((".xml", ".vml")) and not _LOOK.search(path):
            try:
                root = read_xml(content)
            except Invalid:  # a part that somebody attached need not be in order
                continue
            if path != _APP:  # only numbers and kinds of screens, besides the names
                found.passages += _passages(root)
            found.names += _names(root)
    found.names = list(dict.fromkeys(found.names))
    return found


def words_of_look(files: Package) -> str:
    """What its masters, layouts, headers and footers say."""
    return "\n".join(
        passage
        for path, content in files.items()
        if path.endswith(".xml") and _LOOK.search(path) and not path.startswith("[")
        for passage in _passages(read_xml(content))
    )


def _passages(root: Any) -> Iterator[str]:
    for node in root.iter():
        if not isinstance(node.tag, str):
            continue
        said = [node.get(name, "") for name in _SAID]
        if local(node) == "p":
            said.append("".join(each.text or "" for each in node.iter() if _is_text(each)))
        elif not len(node) and not _is_text(node):
            said.append(node.text or "")
        yield from (" ".join(each.split()) for each in said if each.strip())


def _is_text(node: Any) -> bool:
    return isinstance(node.tag, str) and local(node) in _LETTERS


def _names(root: Any) -> Iterator[str]:
    for node in root.iter():
        if not isinstance(node.tag, str):
            continue
        kind = local(node)
        if kind in _NAMED_BY:
            name = node.text or ""
        elif kind in ("cmAuthor", "author"):
            name = node.get("name", "")
        else:
            name = next((v for k, v in node.attrib.items() if k.endswith("}author")), "")
        if name.strip():
            yield " ".join(name.split())
