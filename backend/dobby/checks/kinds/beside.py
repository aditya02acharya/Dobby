"""A shared value that is in a file, though not where the file names it.

"The budget is 520 euros" is wrong for a budget of 512 euros, even if some other sentence has a
512 in it. Only a figure that directly follows its name and ends the clause, or stands alone in the
row of that name, counts as the value that a file gives for it, and only where no year or day is
said: more would find fault with sound files ("the budget is 20 euros above last year's").
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import groupby
from operator import itemgetter

from dobby.evidence.figures import Figure, dates, figures

from .stating import is_same, stems

_CELL = re.compile(r"(?P<sheet>[^!\n]{1,40})![A-Z]{1,3}(?P<row>\d+): (?P<words>.*)")
_PARAGRAPHS = re.compile(r"\n\s*\n|\n(?=\s*(?:[-*+#|]|\d+\.)\s?)")
_LINK = r"(?:is|was|are|were|be|of|at|to|comes|amounts|stands|now|still|exactly|equals)"
_ONLY_LINK = re.compile(_LINK, re.IGNORECASE)
_JOINED = re.compile(rf"[\s:=(*_–—-]*(?:{_LINK}\b[\s:=(*_–—-]*){{0,4}}", re.IGNORECASE)
_BEFORE = re.compile(r"(?:^|[.!?;:]\s)([^.!?;:]*)$")
_ENDS = re.compile(r"[\s)*_]*(?:[.,;:!?](?!\d)|$)")
_LETTERS = re.compile(r"[^\W\d_]{2,}")


@dataclass(frozen=True)
class _Passage:
    parts: list[str]  # the cells of a row, or one paragraph
    heading: str = ""
    dated: bool = False  # the column it is in may be a year


def other_value(text: str, name: str, value: str, unit: str = "", *, workbook: bool = False) -> str:
    """What the text gives as `name` instead of the value, or "" when nothing tells."""
    wanted, about = figures(f"{value} {unit}"), stems(name)
    if len(wanted) != 1 or dates(value) or not about:
        return ""
    [fact] = wanted
    others = []
    for passage in _rows(text) if workbook else _passages(text):
        words = " ".join([passage.heading, *passage.parts])
        if stems(words) & about and any(is_same(fact, f, workbook) for f in figures(words)):
            return ""  # it may be said again for another year or place
        if not passage.dated and not dates(words):
            others += _given(passage.parts, about, fact)
    return next((other.text for other in others), "")


def _given(parts: list[str], about: set[str], fact: Figure) -> list[Figure]:
    """The figures given under the name, of the kind of the fact."""
    if len(parts) > 1:
        name, *others = parts
        cells = [(cell, figure) for cell in others for figure in figures(cell)]
        if len(cells) != 1 or stems(name) != about or re.search(r"\d", name):
            return []
        [(cell, figure)] = cells
        alone = not _LETTERS.search(cell.replace(figure.text, ""))
        return [figure] if alone and _alike(figure, fact) else []
    found = []
    [text] = parts
    end = 0
    for figure in figures(text):
        start = text.index(figure.text, end)
        ahead = _BEFORE.search(text[end:start])
        before = ahead[1] if ahead else text[end:start]
        joined = _joined_words(before)
        end = start + len(figure.text)
        said = _alike(figure, fact) and _ENDS.match(text, end)
        if said and joined and about <= stems(before) and joined in about:
            found.append(figure)
    return found


def _joined_words(before: str) -> str:
    """The start of the last word that the figure belongs to: "budget" in "the budget is"."""
    for word in reversed(list(re.finditer(r"[^\W\d_]{4,}", before))):
        if _JOINED.fullmatch(before, word.end()) and not _ONLY_LINK.fullmatch(word.group()):
            return next(iter(stems(word.group())))
    return ""


def _alike(figure: Figure, fact: Figure) -> bool:
    return figure.unit in ("", fact.unit)


def _passages(text: str) -> Iterator[_Passage]:
    """Paragraphs as one part, table rows as their cells, each with the heading it is under."""
    heading, dated = "", False
    for part in _PARAGRAPHS.split(text):
        line = part.strip()
        if line.startswith("#"):
            heading = line
        elif line.startswith("|"):
            yield _Passage([cell.strip() for cell in line.strip("|").split("|")], heading, dated)
            dated = dated or bool(dates(line))
        elif line:
            dated = False
            yield _Passage([" ".join(line.split())], heading)


def _rows(text: str) -> Iterator[_Passage]:
    """The cells of a workbook, whose words read "Costs!B4: 104", row by row."""
    in_order = ((match["sheet"], match["row"], match["words"]) for match in _CELL.finditer(text))
    for _, sheet in groupby(in_order, key=itemgetter(0)):
        dated = False
        for _, row in groupby(sheet, key=itemgetter(1)):
            cells = [words for _, _, words in row]
            yield _Passage(cells, dated=dated)
            dated = dated or bool(dates(" | ".join(cells)))
