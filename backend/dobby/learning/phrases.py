"""Finding a stated fact in free text, for graders that must not depend on a model.

`104` is found in "104 buses" and "104.", and not in "1,104" or "104.5". Thousands separators, kinds
of dash and quotation mark, letter case and Markdown emphasis make no difference.
"""

import re
from collections.abc import Iterable
from functools import cache

_SAME = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-", "−": "-"})
_GROUPED = re.compile(r"(?<![\d.,])\d{1,3}(?:[, \u00a0\u202f]\d{3})+(?!\d)")


def plain(text: str) -> str:
    text = re.sub(r"[*_`]", "", text.translate(_SAME)).casefold()
    return " ".join(_GROUPED.sub(lambda number: re.sub(r"\D", "", number[0]), text).split())


@cache
def _pattern(phrase: str) -> re.Pattern[str]:
    words = plain(phrase)
    before = r"(?<!\d[.,])" if words[:1].isdigit() else ""
    after = r"(?![.,]\d)" if words[-1:].isdigit() else ""
    return re.compile(rf"(?<!\w){before}{re.escape(words)}(?!\w){after}")


def mentions(text: str, phrase: str) -> bool:
    return _pattern(phrase).search(plain(text)) is not None


def mentions_any(text: str, phrases: Iterable[str]) -> bool:
    return any(mentions(text, phrase) for phrase in phrases)


def missing(text: str, groups: Iterable[Iterable[str]]) -> list[str]:
    """The first phrase of each group of which the text has none."""
    return [next(iter(group)) for group in groups if not mentions_any(text, group)]
