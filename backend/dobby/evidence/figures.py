"""Reads numbers with their units, and dates, out of prose.

A number is kept as the set of values it could mean, because "1.234" is one thing in English and
another in German. Two numbers agree when any of their readings do.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from decimal import ROUND_HALF_UP, Decimal
from itertools import product

from .rows import values_apart

_SCALES = {
    "k": 3, "thousand": 3, "tausend": 3, "mille": 3, "mil": 3,
    "m": 6, "mn": 6, "mio": 6, "million": 6, "millions": 6, "millionen": 6, "millones": 6,
    "bn": 9, "billion": 9, "billions": 9, "milliarden": 9, "mrd": 9, "milliards": 9,
    "tn": 12, "trillion": 12, "trillions": 12, "hundred": 2, "dozen": 0,
}  # fmt: skip
_CURRENCIES = {
    "$": "$", "usd": "$", "us$": "$", "dollar": "$", "dollars": "$",
    "€": "€", "eur": "€", "euro": "€", "euros": "€",
    "£": "£", "gbp": "£", "pound": "£", "pounds": "£", "sterling": "£",
    "¥": "¥", "jpy": "¥", "yen": "¥", "chf": "chf", "₹": "₹", "inr": "₹",
}  # fmt: skip
_UNITS = _CURRENCIES | {
    "%": "%", "percent": "%", "per cent": "%", "pct": "%", "prozent": "%",
    "percentage points": "percentage points", "percentage point": "percentage points",
    "points": "points", "pp": "percentage points",
    "basis points": "basis points", "bps": "basis points",
    "km": "km", "kilometres": "km", "kilometers": "km", "kilometre": "km", "kilometer": "km",
    "miles": "miles", "mile": "miles", "mi": "miles", "metres": "m", "meters": "m",
    "cm": "cm", "mm": "mm", "feet": "feet", "ft": "feet", "inches": "inches",
    "kg": "kg", "kilograms": "kg", "g": "g", "grams": "g", "mg": "mg", "µg": "µg", "mcg": "µg",
    "tonnes": "tonnes", "tonne": "tonnes", "tons": "tons", "ton": "tons", "lb": "lb", "lbs": "lb",
    "litres": "litres", "liters": "litres", "l": "litres", "ml": "ml", "gallons": "gallons",
    "kw": "kW", "mw": "MW", "gw": "GW", "kwh": "kWh", "mwh": "MWh", "gwh": "GWh", "twh": "TWh",
    "°c": "°C", "°f": "°F", "kb": "kB", "mb": "MB", "gb": "GB", "tb": "TB",
    "seconds": "seconds", "second": "seconds", "minutes": "minutes", "minute": "minutes",
    "hours": "hours", "hour": "hours", "days": "days", "day": "days", "weeks": "weeks",
    "week": "weeks", "months": "months", "month": "months", "years": "years", "year": "years",
    "hectares": "hectares", "acres": "acres",
}  # fmt: skip
_UP_TO_TWENTY = (
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen",
    "nineteen", "twenty",
)  # fmt: skip
_TENS = ("thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")
_WORDS = {word: value for value, word in enumerate(_UP_TO_TWENTY)} | {
    word: 10 * value for value, word in enumerate(_TENS, start=3)
}


def _either(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


_SIGN = _either(mark for mark in _CURRENCIES if not mark.isalpha())
_NUMBER = re.compile(
    rf"""
    (?P<minus>(?<![\w)\]%.,])[-\u2212](?=(?:{_SIGN})?\d))?
    (?:(?P<currency>{_SIGN}|\b(?:USD|EUR|GBP|CHF|JPY|INR))\s?(?P<inner_minus>[-\u2212](?=\d))?)?
    (?<![\w.,])(?<![^\W\d][-\u2010\u2011])
    (?P<number>\d{{1,2}}(?:,\d{{2}})+,\d{{3}}
      |\d{{1,3}}(?:[,.'\u2019\u00a0\u202f\u2009]\d{{3}})+(?:[.,]\d+)?
      |\d+(?:[.,]\d+)?)
    (?![\d]|[.,]\d)
    (?:\s?(?P<scale>(?-i:{_either(_SCALES)}|Million|Billion|Millionen|Milliarden|Mio|Mrd|M|K|bn|Bn))\b\.?)?
    (?:[\s\u00a0-]?(?P<unit>{_either(_UNITS)})(?!\w))?
    """,
    re.VERBOSE | re.IGNORECASE,
)
_SPELLED = re.compile(
    rf"\b(?:(?P<tens>{_either(w for w, v in _WORDS.items() if v >= 20)})[- ])?"
    rf"(?P<ones>{_either(_WORDS)})\b(?:\s(?P<scale>{_either(s for s in _SCALES if len(s) > 4)})\b)?"
    rf"(?:\s(?P<unit>{_either(_UNITS)})(?!\w))?",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Figure:
    text: str
    values: frozenset[Decimal]  # every reading, with the scale applied
    bare: frozenset[Decimal]  # without "million", for tables that put it in the heading
    unit: str = ""
    negative: bool = False  # with a minus sign; `values` are without it, as "fell by 5" is

    def agrees(self, other: Figure) -> bool:
        return bool(self.values & other.values)

    @property
    def is_bare(self) -> bool:
        """Without a scale such as "million"."""
        return self.values == self.bare

    def rounds(self, other: Figure) -> bool:
        """Whether this is `other` with fewer digits: "1.2 million" for 1,234,567."""
        return any(
            mine and abs(theirs - mine) < abs(theirs) and _round_like(theirs, mine) == mine
            for mine, theirs in product(self.values, other.values)
        )


def _round_like(value: Decimal, example: Decimal) -> Decimal:
    exponent = example.normalize().as_tuple().exponent
    assert isinstance(exponent, int)  # noqa: S101 (never infinite: it was read from digits)
    return value.quantize(Decimal(1).scaleb(exponent), rounding=ROUND_HALF_UP)


def figures(text: str) -> list[Figure]:
    """Numbers written in digits. Dates and years are left to `dates`."""
    text = without_dates(values_apart(text))
    found = []
    for match in _NUMBER.finditer(text):
        unit = _unit(match["currency"]) or _unit(match["unit"])
        scale = (match["scale"] or "").lower()
        if _is_year(match["number"]) and not (unit or scale):
            continue
        readings = _readings(match["number"])
        figure = _figure(match.group().strip(), readings, scale, unit)
        found.append(replace(figure, negative=bool(match["minus"] or match["inner_minus"])))
    return found


def spelled_figures(text: str) -> list[Figure]:
    """Numbers written in words, up to ninety-nine of a scale: "twelve", "two million"."""
    found = []
    for match in _SPELLED.finditer(text):
        value = Decimal(_WORDS[match["ones"].lower()])
        if match["tens"]:
            value += _WORDS[match["tens"].lower()]
        scale = (match["scale"] or "").lower()
        found.append(_figure(match.group(), frozenset({value}), scale, _unit(match["unit"])))
    return found


def _figure(text: str, readings: frozenset[Decimal], scale: str, unit: str) -> Figure:
    factor = Decimal(12) if scale == "dozen" else Decimal(10) ** _SCALES.get(scale, 0)
    values = frozenset(value * factor for value in readings)
    if scale == "m":  # metres or million
        values |= readings
    return Figure(text, values, readings, unit)


def _unit(text: str | None) -> str:
    return _UNITS.get(" ".join(text.lower().split()), "") if text else ""


def _readings(digits: str) -> frozenset[Decimal]:
    plain = re.sub(r"['\u2019\u00a0\u202f\u2009]", "", digits)
    marks = [mark for mark in plain if mark in ".,"]
    if not marks:
        return frozenset({Decimal(plain)})
    decimal_mark = marks[-1]
    as_decimal = plain.replace("," if decimal_mark == "." else ".", "").replace(decimal_mark, ".")
    as_whole = plain.replace(",", "").replace(".", "")
    if len(set(marks)) == 2:
        return frozenset({Decimal(as_decimal)})
    if len(marks) > 1:
        return frozenset({Decimal(as_whole)})
    if len(plain) - plain.index(decimal_mark) - 1 == 3:
        return frozenset({Decimal(as_decimal), Decimal(as_whole)})
    return frozenset({Decimal(as_decimal)})


def _is_year(number: str) -> bool:
    return len(number) == 4 and number.isdigit() and 1900 <= int(number) <= 2099


# --- Dates ----------------------------------------------------------------------------------

_MONTHS = {
    name: number
    for number, names in enumerate(
        (
            "january jan januar", "february feb februar", "march mar märz", "april apr",
            "may mai", "june jun juni", "july jul juli", "august aug", "september sept sep",
            "october oct oktober", "november nov", "december dec dezember",
        ),
        start=1,
    )
    for name in names.split()
}  # fmt: skip
_MONTH = _either(_MONTHS)
_DAY = r"(?:0?[1-9]|[12]\d|3[01])"
_GAP = r"[^\S\t]"  # not a tab: "May" and "24" beside each other in a table are no date
_DATE = re.compile(
    rf"""
    (?<!\w)(?:
      (?P<iso>\d{{4}}-\d{{2}}-\d{{2}})(?:T\d{{2}}:\d{{2}}(?::\d{{2}}(?:\.\d+)?)?(?:Z|[+-]\d{{2}}:?\d{{2}})?)?
    | (?<!\d[.,])(?P<day>{_DAY})(?:st|nd|rd|th|\.)?{_GAP}(?:of\s)?(?P<month>{_MONTH})\.?
      (?:,?\s(?P<year>\d{{4}}))?
    | (?P<month2>{_MONTH})\.?{_GAP}(?P<day2>{_DAY})(?:st|nd|rd|th)?(?!\d)(?:,?\s(?P<year2>\d{{4}}))?
    | (?P<month3>{_MONTH})\.?,?\s(?P<year3>\d{{4}})
    | (?P<first>\d{{1,2}})[./-](?P<second>\d{{1,2}})[./-](?P<year4>\d{{4}})
    | Q(?P<quarter>[1-4])\s?(?P<year5>\d{{4}})
    | (?P<year6>\d{{4}})[\s-]?Q(?P<quarter2>[1-4])
    )(?!\w)
    """,
    re.VERBOSE | re.IGNORECASE,
)
_COUNTED = re.compile(rf"\s?(?:{_either(_UNITS)}|{_either(_SCALES)})(?!\w)", re.IGNORECASE)
_YEAR = re.compile(r"(?<![\w.,$€£])(?:19|20)\d{2}(?![\w%]|[.,]\d)")


@dataclass(frozen=True)
class Moment:
    text: str
    readings: frozenset[tuple[int, int, int]]  # year, month, day; 0 where it is not given

    def agrees(self, other: Moment) -> bool:
        """Whether `other` gives everything this one does. 0 in this one asks for nothing."""
        return any(
            all(mine in (0, theirs) for mine, theirs in zip(own, their, strict=True))
            for own, their in product(self.readings, other.readings)
        )


def dates(text: str) -> list[Moment]:
    text = values_apart(text)
    found = [
        Moment(match.group(), readings)
        for match in _DATE.finditer(text)
        if (readings := _date_readings(match))
    ]
    rest = without_dates(text)
    found += [
        Moment(match.group(), frozenset({(int(match.group()), 0, 0)}))
        for match in _YEAR.finditer(rest)
        if not _counts_something(rest, match.end())
    ]
    return found


def _date_readings(match: re.Match[str]) -> frozenset[tuple[int, int, int]]:
    part = match.groupdict()
    if part["iso"]:
        year, month, day = (int(piece) for piece in part["iso"].split("-"))
        return frozenset({(year, month, day)})
    if quarter := part["quarter"] or part["quarter2"]:
        # The quarter takes the place of the month, out of the way of real months.
        return frozenset({(int(part["year5"] or part["year6"]), 100 + int(quarter), 0)})
    if part["first"]:
        first, second, year = int(part["first"]), int(part["second"]), int(part["year4"])
        pairs = {(year, second, first), (year, first, second)}
        return frozenset(pair for pair in pairs if pair[1] <= 12 and pair[2] <= 31)
    month = _MONTHS[(part["month"] or part["month2"] or part["month3"]).lower()]
    day = int(part["day"] or part["day2"] or 0)
    year = int(part["year"] or part["year2"] or part["year3"] or 0)
    return frozenset({(year, month, day)})


def without_dates(text: str) -> str:
    """With blanks for every date that is read here, so that all else keeps its place."""
    return _DATE.sub(lambda match: " " * len(match.group()), text)


def _counts_something(text: str, end: int) -> bool:
    """ "2000 buses" is a number; "2000 was" and "2000." are a year. Only units tell for sure."""
    return _COUNTED.match(text, end) is not None
