"""Whether a text states a value that several files share, in whichever way each of them writes it.

A report says 12.5 %, the workbook behind it holds 0.125 or 0.12496, and a slide says €412 thousand
for 412,345. All of these agree.
"""

import re
from decimal import Decimal

from dobby.evidence.figures import Figure, Moment, dates, figures
from dobby.evidence.locate import SearchableText, locate

_WORD = re.compile(r"[^\W\d_]{4,}")


def stems(text: str) -> set[str]:
    """The longer words, without the ends that change with number and tense."""
    return {word.casefold()[:6] for word in _WORD.findall(text)}


def states(text: str, value: str, unit: str = "", *, workbook: bool = False) -> bool:
    """`workbook`: the words of one, in which a percentage is stored as a fraction."""
    wanted, days = figures(f"{value} {unit}"), dates(value)
    if not wanted and not days:
        return locate(SearchableText(text), value).found or value in text
    there, days_there = figures(text), dates(text)
    return all(any(is_same(each, other, workbook) for other in there) for each in wanted) and all(
        any(_is_same_day(day, other) for other in days_there) for day in days
    )


def is_same(wanted: Figure, other: Figure, workbook: bool) -> bool:
    """Whether `other` is the wanted figure, in one of the ways of writing it."""
    if wanted.agrees(other) or _is_longer(other, wanted.bare):
        return True
    if not other.is_bare and other.rounds(wanted):  # "€412 thousand" for 412,345
        return True
    fractions = frozenset(value / 100 for value in wanted.bare)
    return (
        workbook
        and wanted.unit == "%"
        and (bool(fractions & other.bare) or _is_longer(other, fractions))
    )


def _is_same_day(wanted: Moment, other: Moment) -> bool:
    """Also "on 4 May", without the year, for 4 May 2027."""
    return wanted.agrees(other) or (other.agrees(wanted) and all(day for *_, day in other.readings))


def _is_longer(other: Figure, values: frozenset[Decimal]) -> bool:
    """Whether `other` is one of the values with more digits after it, such as 412.3456 for 412.35.

    All digits of the value count, also zeros at its end: 118 is not 120.
    """
    return any(
        abs(there - value) <= _half_of_last_digit(value)
        for there in other.values
        for value in values
        if there != there.to_integral_value()
    )


def _half_of_last_digit(value: Decimal) -> Decimal:
    return Decimal((0, (5,), int(value.as_tuple().exponent) - 1))
