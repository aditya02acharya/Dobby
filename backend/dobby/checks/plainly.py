"""Findings in the words of whoever reads the result: figures and cells as its file shows them."""

import re

from dobby.core.characters import cut

from .records import JobRecords
from .words import ended

_CELL = re.compile(
    # Excel allows 31 letters in the name of a sheet, an apostrophe among them.
    r"(?:(?<!\w)'(?P<quoted>[^\n]{1,40}?)'|(?P<bare>\w+))!\$?(?P<first>[A-Z]{1,3})\$?(?P<row>[1-9]\d{0,6})"
    r"(?::\$?(?P<last>[A-Z]{1,3})\$?(?P<until>[1-9]\d{0,6}))?(?!\w)"
)
_MARKER = re.compile(r"\s*\[\^c\d+\]")
_OURS = {"claim": "statement", "clause": "line"}
_NUMBERED = re.compile(r"\b(claim|clause)(s?)(?= \d)", re.IGNORECASE)
# As a program prints an amount. A year with a fraction is more likely a version or a date.
_AS_PRINTED = re.compile(r"(?<![\w.,\-/])(-?)(?!(?:19|20)\d\d\.)(\d{4,}\.\d+)(?![\w%]|[.,]\d)")
_WITH_COMMA = re.compile(r"(?<![\w.,])(?:\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+,\d{1,2})(?![\w]|[.,]\d)")
_WITH_POINT = re.compile(r"(?<![\w.,])(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d{1,2})(?![\w]|[.,]\d)")
# German, Dutch, French, Spanish, Portuguese and Italian, by the words that no sentence lacks.
_COMMA_LANGUAGES = re.compile(
    r"\b(?:und|der|die|das|für|mit|ein|eine|het|een|voor|met|et|les|des|une|pour|avec|el|los|las"
    r"|para|con|uma|il|gli|della|per)\b",
    re.IGNORECASE,
)
_ENGLISH = re.compile(r"\b(?:the|and|of|for|with|a|is|in)\b", re.IGNORECASE)
_SENTENCE = re.compile(r"(?<=[.!?…])[”’\"')]*\s+(?=[\"“„«‘]?(?P<begins>\w))")
# "Dr. Weber", "St. Gallen", "J. Smith", "U.S. Army", "e.g. Berlin" go on behind the full stop.
_SHORTENED = re.compile(
    r"(?:^|[\s(“„\"])(?:\w|(?:\w+\.)+\w+|Dr|Prof|Mr|Mrs|Ms|St|Nr|No|Art|Abs|Inc|Ltd|Co|bzw|ca|vs|inkl"
    r"|exkl|evtl|ggf|etc|Sr|Sra|Mme|Mlle)\.$"
)
_QUOTED = re.compile(r"“[^”]*”?")
_SHORTEST = 25  # characters; less is an abbreviation such as "inkl." more often than a sentence
_LONGEST = 240
_SWAPPED = str.maketrans(",.", ".,")
_NOTHING = 1e-6  # what a program carried along behind the digits that count
_WORDS_IN_FORMAT = re.compile(r'"[^"]*"|\[[^\]]*\]|\\.|_.|\s')
_DECIMALS = re.compile(r"[0#?]\.([0#?]+)")


def writes_comma(records: JobRecords) -> bool:
    """Whether whoever asked writes "84.533,30" and not "84,533.30"."""
    said = "\n".join(
        [
            records.job.request,
            *(each.text for each in records.typed),
            *(each.text for each in records.active_clauses),
        ]
    )
    commas, points = len(_WITH_COMMA.findall(said)), len(_WITH_POINT.findall(said))
    if commas == points:  # mostly because there is no amount in it: then the language tells
        commas, points = len(_COMMA_LANGUAGES.findall(said)), len(_ENGLISH.findall(said))
    return commas > points


def plainly(words: str, *, comma: bool, most: int = _LONGEST) -> str:
    """The first sentence, without the notation of programs. At most `most` characters of it."""
    words = _MARKER.sub("", " ".join(words.split()))
    said, at = [], 0
    for quoted in _QUOTED.finditer(words):  # what somebody wrote stays as they wrote it
        said += [_translated(words[at : quoted.start()], comma=comma), quoted[0]]
        at = quoted.end()
    words = "".join([*said, _translated(words[at:], comma=comma)])
    return cut(ended(_first_sentence(words)), most) if words else ""


def _translated(words: str, *, comma: bool) -> str:
    words = _NUMBERED.sub(_ours, _CELL.sub(_place, words))
    return _AS_PRINTED.sub(lambda each: each[1] + _amount(each[2], comma=comma), words)


def _amount(printed: str, *, comma: bool) -> str:
    """With two digits after the point, and with up to four where they say something: two figures
    that differ must not look the same."""
    value = float(printed)
    decimals = next((n for n in (2, 3) if abs(round(value, n) - value) < _NOTHING), 4)
    return amount(value, decimals, comma=comma)


def as_shown(value: float, number_format: str, *, comma: bool) -> str:
    """A figure of a workbook as its cell shows it: "84.533,30"."""
    shape = _WORDS_IN_FORMAT.sub("", number_format.split(";")[0])
    if "%" in shape:
        return as_shown(value * 100, shape.replace("%", ""), comma=comma) + "%"
    # Such as "General", a scientific one, or one in thousands.
    if not re.search(r"[0#]", shape) or re.search(r"E[+-]|,(?:\.|$)", shape):
        return f"{value:.12g}".replace(".", "," if comma else ".")
    found = _DECIMALS.search(shape)
    digits = found[1] if found else ""
    wanted = digits.count("0")  # the others are left out when they are nothing
    while len(digits) > wanted and round(value, len(digits) - 1) == round(value, len(digits)):
        digits = digits[:-1]
    return amount(value, len(digits), comma=comma, apart="," in shape)


def amount(value: float, decimals: int, *, comma: bool, apart: bool = True) -> str:
    shown = f"{value:,.{decimals}f}" if apart else f"{value:.{decimals}f}"
    return shown.translate(_SWAPPED) if comma else shown


def _place(found: re.Match[str]) -> str:
    cells = f"{found['first']}{found['row']}"
    if found["last"]:
        cells += f" to {found['last']}{found['until']}"
    sheet = found["bare"] or found["quoted"].replace("''", "'")
    return f"{cells} on the sheet “{sheet}”"


def _ours(found: re.Match[str]) -> str:
    word = _OURS[found[1].lower()] + found[2]
    return word.capitalize() if found[1][0].isupper() else word


def _first_sentence(words: str) -> str:
    for end in _SENTENCE.finditer(words):
        first = words[: end.end()].rstrip()
        in_quotes = first.count("“") > first.count("”")
        is_end = end["begins"].isupper() and not _SHORTENED.search(words[: end.start()])
        if is_end and end.start() >= _SHORTEST and not in_quotes:
            return first
    return words
