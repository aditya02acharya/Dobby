"""Whether a sentence says a figure or a date that the material does not have."""

import re
import unicodedata
from functools import cached_property

from .figures import Figure, Moment, dates, figures, spelled_figures, without_dates

_DIGITS = re.compile(r"\d+")
_DAYS = 31
_NEAR = 20  # characters between the parts of one date


class Material:
    """A text, read once for any number of sentences."""

    def __init__(self, text: str) -> None:
        self.text = text

    @cached_property
    def figures(self) -> list[Figure]:
        return figures(self.text)

    @cached_property
    def numbers(self) -> list[Figure]:
        """Also those written as words."""
        return [*self.figures, *spelled_figures(self.text)]

    @cached_property
    def dates(self) -> list[Moment]:
        return dates(self.text)

    @cached_property
    def digits(self) -> str:
        return _plain(self.text)

    def states(self, sentence: str, also: str = "") -> bool:
        """Every figure and every date of the sentence is in the text, or in `also`. Whether it
        means the same there is not looked at."""
        parts = [self, *([Material(also)] if also else [])]
        numbers = [each for part in parts for each in part.numbers]
        dated = [each for part in parts for each in part.dates]
        return (
            all(
                any(each.agrees(other) and each.unit in ("", other.unit) for other in numbers)
                for each in figures(sentence)
            )
            and all(any(each.agrees(other) for other in dated) for each in dates(sentence))
            and all(
                any(re.search(_together(group), part.digits) for part in parts)
                for group in _dated(_plain(without_dates(sentence)))
            )
        )


def _plain(text: str) -> str:
    """With the digits of every script written as ours."""
    return "".join(
        str(unicodedata.digit(each)) if each.isdecimal() else each
        for each in unicodedata.normalize("NFKC", text)
    )


def _dated(sentence: str) -> list[list[str]]:
    """Each year with the days and months around it, for the languages whose dates `figures` does
    not read: what stands close together here has to stand so in the text too."""
    groups: list[list[re.Match[str]]] = []
    for run in _DIGITS.finditer(sentence):
        if not _is_year(run) and int(run[0]) > _DAYS:
            continue
        last = groups[-1] if groups else []
        # The year stands at the same end of every date of a sentence.
        is_whole = _is_year(run) and any(map(_is_year, last))
        is_whole |= len(last) > 1 and _is_year(last[-1])
        if last and not is_whole and run.start() - last[-1].end() <= _NEAR:
            last.append(run)
        else:
            groups.append([run])
    return [[each[0] for each in group] for group in groups if any(map(_is_year, group))]


def _is_year(run: re.Match[str]) -> bool:
    return len(run[0]) == 4 and run[0][0] in "12"


def _together(parts: list[str]) -> str:
    between = rf"\D{{1,{_NEAR}}}"
    return rf"(?<!\d){between.join(parts)}(?!\d)"
