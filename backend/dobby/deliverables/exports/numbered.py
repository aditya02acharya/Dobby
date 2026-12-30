"""Replaces markers by numbers in brackets, in files that are not written from Markdown."""

from collections.abc import Sequence
from typing import Any

from dobby.evidence.marks import MARKER

from .notes import SourceNotes


def numbered(text: str, notes: SourceNotes) -> str:
    """`grew by 4 %[^c12]` becomes `grew by 4 % [3]`."""

    def number(start: int, claim: str) -> str:
        space = " " if start and not text[start - 1].isspace() and text[start - 1] != "]" else ""
        return f"{space}[{notes.number(int(claim))}]"

    return MARKER.sub(lambda match: number(match.start(), match[1]), text)


def number_across(nodes: Sequence[Any], notes: SourceNotes) -> bool:
    """The same for the text of XML elements that together make a paragraph.

    Office cuts text into pieces wherever the look or the spelling language changes, so one marker
    can lie in several. Its number goes where the marker starts. Returns whether there was any.
    """
    pieces = [node.text or "" for node in nodes]
    whole = "".join(pieces)
    found = list(MARKER.finditer(whole))
    number_in_order(whole, notes)
    for match in reversed(found):
        before = whole[match.start() - 1 : match.start()] if match.start() else ""
        space = " " if before and not before.isspace() and before != "]" else ""
        _replace(pieces, match.start(), match.end(), f"{space}[{notes.number(int(match[1]))}]")
    for node, piece in zip(nodes, pieces, strict=True):
        if (node.text or "") != piece:
            node.text = piece
            node.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    return bool(found)


def number_everything(root: Any, notes: SourceNotes) -> bool:
    """Every paragraph and every value of a chart in one part of an Office file."""
    changed = False
    for paragraph in root.iter("{*}p"):
        changed |= number_across(list(paragraph.iter("{*}t")), notes)
    for value in root.iter("{http://schemas.openxmlformats.org/drawingml/2006/chart}v"):
        changed |= number_across([value], notes)
    return changed


def number_in_order(text: str, notes: SourceNotes) -> None:
    """Hand out the numbers as the reader meets them, whatever order the file is written in."""
    for match in MARKER.finditer(text):
        notes.number(int(match[1]))


def _replace(pieces: list[str], start: int, end: int, new: str) -> None:
    position = 0
    for index, piece in enumerate(pieces):
        first, last = max(start - position, 0), min(end - position, len(piece))
        if first < last:
            pieces[index] = piece[:first] + new + piece[last:]
            new = ""
        position += len(piece)
