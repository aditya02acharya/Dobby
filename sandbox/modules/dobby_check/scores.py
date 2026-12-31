"""Adds up the bars of a score. verovio draws and plays a wrong one without a word."""

import itertools
import re
from collections.abc import Iterator
from dataclasses import dataclass
from fractions import Fraction
from xml.etree import ElementTree
from xml.etree.ElementTree import Element

import verovio

_LONG = {"breve": Fraction(2), "long": Fraction(4)}
_VOICE = re.compile(r"(?:^|\[)V:\s*([^\s\]]+)", re.MULTILINE)


@dataclass(frozen=True)
class _Bar:
    number: str
    wanted: Fraction
    lengths: list[Fraction]  # one for each staff: of its longest voice, as others may only join in
    repeats: bool

    @property
    def shortest(self) -> Fraction:
        return min(self.lengths, default=self.wanted)


def check_score(data: str) -> None:
    """`data` is what loadData gets: ABC, MusicXML or MEI."""
    if not data.lstrip().startswith("<") and len(set(_VOICE.findall(data))) > 1:
        raise ValueError(
            "verovio plays the voices of ABC one after the other. Write several as MusicXML."
        )
    toolkit = verovio.toolkit()
    if not toolkit.loadData(data):
        raise ValueError(f"verovio cannot read the score: {toolkit.getLog().strip()}")
    root = ElementTree.fromstring(toolkit.getMEI())
    if root.find(".//{*}measure") is None:
        raise ValueError("The score has no bars.")
    bars = list(_bars(root))
    for index, bar in enumerate(bars):
        for length in bar.lengths:
            if length != bar.wanted and not _is_part(bars, index, length):
                raise ValueError(
                    f"Bar {bar.number} lasts {length} of a whole note, and its time is "
                    f"{bar.wanted}. Count its notes and rests. In ABC verovio passes over "
                    "the length behind a chord, so write [G2B2] and not [GB]2, and over a triplet "
                    "of quarters, which needs MusicXML."
                )


def _is_part(bars: list[_Bar], index: int, length: Fraction) -> bool:
    """Whether a short bar is an upbeat, or is made whole by the bar that is played beside it."""
    bar, first = bars[index], bars[0]
    if len(set(bar.lengths)) > 1:
        return False
    others = bars[max(0, index - 1) : index] + bars[index + 1 : index + 2]
    if index == len(bars) - 1 or bar.repeats:
        others.append(first)
    if index == 0:
        others.append(bars[-1])
        if length <= bar.wanted / 2:
            return True
    return any(length + other.shortest == bar.wanted for other in others)


def _bars(root: Element) -> Iterator[_Bar]:
    wanted: Fraction | None = None
    counted = itertools.count(1)
    for element in root.iter():
        if _kind(element) != "measure":
            wanted = _time(element) or wanted
            continue
        number = element.get("n", str(next(counted)))
        if wanted is None or element.get("metcon") == "false":  # in free time, or meant so
            continue
        yield _Bar(
            number,
            wanted,
            [
                max(
                    (_length(layer, wanted) for layer in staff.iterfind("{*}layer")), default=wanted
                )
                for staff in element.iterfind("{*}staff")
            ],
            "rpt" in element.get("right", ""),
        )


def _kind(element: Element) -> str:
    return element.tag.rpartition("}")[2]


def _time(element: Element) -> Fraction | None:
    prefix = "" if _kind(element) == "meterSig" else "meter."
    count, unit = element.get(f"{prefix}count"), element.get(f"{prefix}unit")
    if not count or not unit or unit == "0":  # M:none of ABC is 0/0
        return None
    return Fraction(sum(map(int, count.split("+"))), int(unit))


def _length(element: Element, bar: Fraction) -> Fraction:
    """Of everything in it, in whole notes. What fills its bar is written without a length."""
    total = Fraction()
    for child in element:
        kind = _kind(child)
        if kind in ("mRest", "multiRest", "mSpace", "mRpt", "fTrem"):
            return bar
        if child.get("grace"):
            continue
        if written := child.get("dur"):
            total += _duration(written, int(child.get("dots", 0)))
        elif kind == "tuplet":
            ratio = Fraction(int(child.get("numbase", 2)), int(child.get("num", 3)))
            total += _length(child, bar) * ratio
        else:
            total += _length(child, bar)
    return total


def _duration(written: str, dots: int) -> Fraction:
    plain = _LONG.get(written) or Fraction(1, int(written))
    return plain * (2 - Fraction(1, 2**dots))
