"""Dates as documents state them. What is ambiguous or incomplete counts as not stated.

A limit such as "nothing published after June" rests on these, so a guess would do harm: a year
alone, `03/04/2026` or the most prominent date on a page gives no date here.
"""

import re
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime

_MONTHS = [
    "january", "february", "march", "april", "may", "june", "july", "august", "september",
    "october", "november", "december",
]  # fmt: skip
_MONTH = "|".join(f"{name[:3]}(?:{name[3:]})?" if len(name) > 3 else name for name in _MONTHS)
_MONTH = _MONTH.replace("sep(?:tember)?", "sep(?:t(?:ember)?)?")

_WRITTEN = (
    rf"(?P<d1>\d{{1,2}})(?:st|nd|rd|th)?\.?\s+(?P<m1>{_MONTH})\.?,?\s+(?P<y1>\d{{4}})"
    rf"|(?P<m2>{_MONTH})\.?\s+(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?,?\s+(?P<y2>\d{{4}})"
    r"|(?P<y3>\d{4})[-/](?P<m3>\d{2})[-/](?P<d3>\d{2})"
    r"|(?P<d4>\d{1,2})\.(?P<m4>\d{1,2})\.(?P<y4>\d{4})"  # with dots, the day comes first
)
_TIME = r"(?:,?\s+(?:at\s+)?\d{1,2}:\d{2}[^\n]{0,25})?"
_DATE = re.compile(rf"(?:{_WRITTEN}){_TIME}", re.IGNORECASE)
WRITTEN_DATE = re.sub(r"\?P<\w+>", "?:", _WRITTEN)
"""The pattern of a date in full, for use inside another one."""

_STATEMENT = re.compile(
    r"(?:^|[.|•·:;–—-]\s*)(?:first\s+|originally\s+)?"
    r"(?:published|posted|date of publication|publication date|date published|release date)"
    rf"(?:\s+on)?\s*:?\s*(?:{_WRITTEN})",
    re.IGNORECASE | re.MULTILINE,
)
_IN_PATH = re.compile(r"/(\d{4})/(\d{1,2})/(\d{1,2})(?:/|$)")
_OPENING = 3000  # characters: a publication date stands near the top
_FIRST_YEAR = 1500


def read_date(written: str) -> datetime | None:
    """One date and nothing else, as in metadata. A date without a time is midnight UTC."""
    written = written.strip()
    for read in (datetime.fromisoformat, parsedate_to_datetime):
        try:
            moment = read(written)
        except ValueError, TypeError, IndexError:
            continue
        if len(written) < len("2026-01-01") and not written.isdecimal():
            return None
        return _checked(moment)
    match = _DATE.fullmatch(written)
    return _from(match) if match else None


def stated_date(text: str) -> datetime | None:
    """From a statement such as "Published 3 November 2026" near the start."""
    match = _STATEMENT.search(text[:_OPENING])
    return _from(match) if match else None


def date_in_path(path: str) -> datetime | None:
    """News sites put the day of publication into the address: /2026/11/08/title."""
    match = _IN_PATH.search(path)
    return _moment(int(match[1]), int(match[2]), int(match[3])) if match else None


def write_date(moment: datetime) -> str:
    return f"{moment.day} {moment:%B %Y}"


def _from(match: re.Match[str]) -> datetime | None:
    parts = {name[0]: value for name, value in match.groupdict().items() if value is not None}
    month = parts["m"].lower()
    number = (
        int(month)
        if month.isdecimal()
        else next(i for i, name in enumerate(_MONTHS, 1) if name.startswith(month[:3]))
    )
    return _moment(int(parts["y"]), number, int(parts["d"]))


def _moment(year: int, month: int, day: int) -> datetime | None:
    try:
        midnight = date(year, month, day)
    except ValueError:
        return None
    return _checked(datetime(midnight.year, midnight.month, midnight.day, tzinfo=UTC))


def _checked(moment: datetime) -> datetime | None:
    if moment.year < _FIRST_YEAR:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)
