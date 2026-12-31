"""Finds shapes that a browser leaves out without a word."""

import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from xml.etree import ElementTree

# How many numbers each command of a path takes at a time.
_NUMBERS = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7, "Z": 0}
_NUMBER = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
_ONE = re.compile(rf"\s*,?\s*({_NUMBER})")
_FLAG = re.compile(r"\s*,?\s*([01])")  # of an arc: "a1 1 0 0110 10" is written without spaces
_COMMAND = re.compile(r"[\s,]*([A-Za-z])")
_SHOWN = 40
_REST_IS_EMPTY = re.compile(r"\s*$")
_NO_NUMBER = re.compile(r"\b(?:(?i:nan|inf|infinity|undefined)|None)\b")  # "none" is a transform
# fmt: off
_PLACES = {
    "x", "y", "x1", "y1", "x2", "y2", "cx", "cy", "r", "rx", "ry", "fx", "fy", "dx", "dy",
    "width", "height", "points", "transform", "viewbox", "offset",
}
# fmt: on


def check_drawing(path: str | Path) -> None:
    try:
        root = ElementTree.parse(path).getroot()
    except ElementTree.ParseError as error:
        raise ValueError(f"No browser opens {path}: {error}") from error
    refuse_broken_drawings((each.tag.rpartition("}")[2], each.attrib) for each in root.iter())


def refuse_broken_drawings(elements: Iterable[tuple[str, Mapping[str, object]]]) -> None:
    for tag, attributes in elements:
        if tag == "path" and (fault := _fault_in(str(attributes.get("d", "")))):
            raise ValueError(
                f"A path is drawn only up to {fault}. Leave out shapes without points."
            )
        for name, value in attributes.items():
            if name.lower() in _PLACES and _NO_NUMBER.search(str(value)):
                raise ValueError(f'{name}="{value}" of a <{tag}> is no number, so it is not drawn.')


def _fault_in(path: str) -> str:
    """The place where a browser stops reading, or nothing."""
    at = 0
    while not _REST_IS_EMPTY.match(path, at):
        command = _COMMAND.match(path, at)
        if not command or (kind := command[1].upper()) not in _NUMBERS or (not at and kind != "M"):
            return _place(path, at)
        start, at = at, command.end()
        rounds = 0
        while (kind != "Z" or not rounds) and (not rounds or _ONE.match(path, at)):
            for index in range(_NUMBERS[kind]):
                number = (_FLAG if kind == "A" and index in (3, 4) else _ONE).match(path, at)
                if not number:
                    return _place(path, start)
                at = number.end()
            rounds += 1
    return ""


def _place(path: str, at: int) -> str:
    return f"“{path[at : at + _SHOWN].strip()}”"
