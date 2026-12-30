"""Whether an amount that a model read out of a request is the one the words give.

The words are the person's, so code can hold the amount against them: the number, its unit, and a
date where one is written out. "By Friday" says no date, and then nothing is compared.
"""

import re
from collections.abc import Iterator
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from dobby.evidence.figures import Moment, dates, figures, spelled_figures

_IN_MINUTES = {
    "minutes": 1, "minute": 1, "minuten": 1, "mins": 1, "min": 1,
    "hours": 60, "hour": 60, "hrs": 60, "hr": 60, "h": 60, "stunden": 60, "stunde": 60,
    "heures": 60, "heure": 60, "horas": 60, "hora": 60,
    "days": 1_440, "day": 1_440, "tage": 1_440, "tagen": 1_440, "tag": 1_440, "tages": 1_440,
    "jours": 1_440, "jour": 1_440, "d\u00edas": 1_440, "d\u00eda": 1_440,
    "weeks": 10_080, "week": 10_080, "wochen": 10_080, "woche": 10_080,
    "semaines": 10_080, "semaine": 10_080, "semanas": 10_080, "semana": 10_080,
    "months": 43_800, "month": 43_800, "monate": 43_800, "monaten": 43_800, "monat": 43_800,
    "mois": 43_800, "meses": 43_800, "mes": 43_800,
    "years": 525_960, "year": 525_960, "jahre": 525_960, "jahren": 525_960, "jahr": 525_960,
    "ans": 525_960, "an": 525_960, "a\u00f1os": 525_960, "a\u00f1o": 525_960,
    "fortnight": 20_160, "quarters": 131_490, "quarter": 131_490, "quartal": 131_490,
    "decade": 5_259_600, "decades": 5_259_600,
}  # fmt: skip
_HALF = frozenset({"half", "halbe", "halben", "demi"})
# Said in another order or in one word, put the way the pattern below reads it.
_WORDED = (
    (re.compile(r"\b(?:a\s+)?quarter\s+of\s+an\s+hour\b", re.IGNORECASE), "15 minutes"),
    (re.compile(r"\band\s+a\s+half\s+([^\W\d_]+)", re.IGNORECASE), r"\1 and a half"),
    (re.compile(r"\b(?:anderthalb|eineinhalb)\b", re.IGNORECASE), "1.5"),
    (re.compile(r"\ba\s+couple\s+of\b", re.IGNORECASE), "2"),
)
_UNITS = "|".join(sorted(_IN_MINUTES, key=len, reverse=True))
_SPAN = re.compile(
    rf"(?P<before>(?:(?<![^\W\d_])(?:[^\W\d_]+[\s-]+){{1,3}})?|\d+(?:[.,]\d+)?[\s-]*)\b(?P<unit>(?<!\d){_UNITS}"
    rf"|(?<=\d)(?:{_UNITS}))\b(?P<half>\s+and\s+a\s+half)?",
    re.IGNORECASE,
)
_LEEWAY = Decimal("0.03")  # months and years have no fixed length


def disagreement(field: str, value: Any, words: str) -> str:
    """Why the value cannot come from these words. Empty when it can."""
    match field:
        case "budget_usd":
            return _money(Decimal(value), words)
        case "working_minutes":
            return _time(value, words, unit=1, called="minutes")
        case "freshness_days":
            return _time(value, words, unit=1_440, called="days")
        case "deadline_at" | "as_of":
            return _date(datetime.fromisoformat(value), words)
    return ""


def _money(value: Decimal, words: str) -> str:
    given = [*figures(words), *spelled_figures(words)]
    in_cents = re.search(r"\bcents?\b", words, re.IGNORECASE)
    meant = value * 100 if in_cents else value
    if any(each.unit in ("", "$") and meant in each.values for each in given):
        return ""
    if not given and value == 1 and re.search(r"\ba\s+(?:dollar|buck)\b", words, re.IGNORECASE):
        return ""
    if any(value in each.values for each in given):
        return "The amount is not in dollars, and Dobby counts in dollars."
    return f"The words do not say ${value}."


def _time(value: int, words: str, *, unit: int, called: str) -> str:
    spans = list(_spans(words))
    if not spans:  # a language whose units are not known here still has its digits
        factors = [each for each in (1, 60, 1_440, 10_080, 43_800, 525_960) if each >= unit]
        spans = [number * f for each in figures(words) for number in each.values for f in factors]
    else:
        spans.append(sum(spans, Decimal(0)))  # "1 hour 30 minutes"
    if any(abs(span / unit - value) <= max(1, value * _LEEWAY) for span in spans if span >= unit):
        return ""
    return f"The words do not say {value} {called}."


def _spans(words: str) -> Iterator[Decimal]:
    """Lengths of time in minutes. "This week" and "an hour" are one."""
    for pattern, plain in _WORDED:
        words = pattern.sub(plain, words)
    for match in _SPAN.finditer(words):
        before = match["before"]
        numbers = [
            max(each.values) for each in [*figures(before), *spelled_figures(before)] if each.values
        ]
        count = min(numbers) if numbers else Decimal(1)
        if _HALF & set(re.findall(r"\w+", before.casefold())):
            count = Decimal("0.5") if not numbers else count
        if match["half"]:
            count += Decimal("0.5")
        yield count * _IN_MINUTES[match["unit"].casefold()]


def _date(value: datetime, words: str) -> str:
    """ "Before 1 January 2024" ends on the day before, so a day either way is no difference."""
    given = dates(words)
    near = [value + timedelta(days=days) for days in (-1, 0, 1)]
    if not given or any(_is_on(each, day) for each in given for day in near):
        return ""
    return f"The words do not say {value:%d %B %Y}."


def _is_on(said: Moment, day: datetime) -> bool:
    return any(
        year in (0, day.year)
        and (month in (0, day.month) or month == 101 + (day.month - 1) // 3)  # a quarter
        and date in (0, day.day)
        for year, month, date in said.readings
    )
