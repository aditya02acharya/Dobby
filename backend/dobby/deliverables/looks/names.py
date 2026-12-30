"""Names in Office files, as lxml writes them."""

import re
from typing import Any

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
LONGEST_NAME = 80  # letters of a typeface or layout: an agent reads them at every step
_PATH = re.compile(r"\\|^\s*(?:/|~/|file:)", re.IGNORECASE)
_PREFIXES = {"a": A, "p": P, "r": R, "w": W}


def full(name: str) -> str:
    """ "p:sldSz" with its namespace written out."""
    prefix, _, local = name.partition(":")
    return f"{{{_PREFIXES[prefix]}}}{local}"


def local(node: Any) -> str:
    """The name of an element without its namespace."""
    return str(node.tag).rpartition("}")[2]


def drop(node: Any) -> None:
    """Out of its parent, with everything in it. Words after it stay."""
    parent = node.getparent()
    if parent is None:
        return
    if node.tail:
        before = node.getprevious()
        if before is not None:
            before.tail = (before.tail or "") + node.tail
        else:
            parent.text = (parent.text or "") + node.tail
    parent.remove(node)


def drop_paths(root: Any) -> None:
    """Office describes a picture by the path that it came from, with the name of a person in it."""
    for node in root.iter():
        if local(node) in ("docPr", "cNvPr") and _PATH.search(node.get("descr", "")):
            del node.attrib["descr"]
