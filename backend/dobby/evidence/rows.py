"""Tells the commas between the values of a CSV row from those inside a number.

"1,234" is one number in a sentence and two values in a row. A line is a row when its commas
stand without a space and one of them is no part of a number; so is a line beside such a row
with as many commas. Quotation marks keep what is between them together, and where semicolons, tabs
or bars separate the values, a comma may be a decimal one.
"""

import re

_QUOTED = re.compile(r'"[^"\n]*"')
_OTHER_SEPARATOR = re.compile(r"[;\t|](?! )")
_LOOSE = re.compile(r",[ \t]+\S")  # a comma of a sentence
_BETWEEN_DIGITS = re.compile(r"(?<=\d),(?=\d)")
_RUN = re.compile(r"\d[\d.,]*,[\d.,]*\d")  # digits with a comma among them
_ONE_NUMBER = re.compile(
    r"\d{1,3}(?:,\d{3})+(?:\.\d+)?"  # 1,234,567.8
    r"|\d{1,2}(?:,\d{2})+,\d{3}(?:\.\d+)?"  # 12,34,567 as in India
    r"|\d{1,3}(?:\.\d{3})+,\d+"  # 1.234,5
    r"|\d+,\d+"  # 1234,5
)


def values_apart(text: str) -> str:
    """The text with a semicolon for each comma that separates values. Every offset stays.

    So does the end of a row become one, or "Jan,24" and "Feb,31" would hold the 24th of February.
    """
    lines = text.split("\n")
    bare = [_QUOTED.sub(lambda match: "_" * len(match.group()), line) for line in lines]
    rows = _rows(bare)
    parts = []
    before = False
    for number, (line, plain) in enumerate(zip(lines, bare, strict=True)):
        is_row = number in rows or _OTHER_SEPARATOR.search(plain) is not None
        if number:
            parts.append(";" if is_row and before else "\n")
        parts.append(_separated(line, plain) if number in rows else _RUN.sub(_run_apart, line))
        before = is_row
    return "".join(parts)


def _rows(lines: list[str]) -> set[int]:
    # The comma at the end of "It costs 13,925 euros," belongs to a sentence that goes on.
    between = [
        _BETWEEN_DIGITS.sub("", line.rstrip().removesuffix(",")).count(",") for line in lines
    ]
    commas = [
        0
        if _LOOSE.search(line) or 0 < len(_OTHER_SEPARATOR.findall(line)) >= sure
        else line.count(",")
        for line, sure in zip(lines, between, strict=True)
    ]
    found = {number for number, sure in enumerate(between) if commas[number] and sure}
    for beside, order in ((-1, range(1, len(lines))), (1, range(len(lines) - 2, -1, -1))):
        for number in order:
            same = commas[number] == commas[number + beside]
            if commas[number] and same and number + beside in found:
                found.add(number)
    return found


def _separated(line: str, plain: str) -> str:
    return "".join(
        ";" if mark == "," else character for character, mark in zip(line, plain, strict=True)
    )


def _run_apart(match: re.Match[str]) -> str:
    """ "110,40,24" is no number, whatever stands around it."""
    run = match.group()
    return run if _ONE_NUMBER.fullmatch(run) else run.replace(",", ";")
