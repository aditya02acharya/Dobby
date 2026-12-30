"""Where a value literally stands in a text, however its thousands are separated."""

import re
from collections.abc import Iterator
from dataclasses import dataclass

_CELL = re.compile(r"([^!\n]{1,40}![A-Z]{1,3}\d+): (.*)")
_PART = re.compile(r"## (Slide \d+|File \S+)")
_NUMBER = re.compile(r"[-−]?\d{1,3}(?:[,.\u00a0\u202f’' ]\d{3})+(?:[.,]\d+)?|[-−]?\d+(?:[.,]\d+)?")
_LONGEST_LINE = 300


@dataclass(frozen=True)
class Mention:
    where: str  # "line 12", "Costs!B4", "slide 3, line 40"
    text: str


def mentions(text: str, value: str) -> Iterator[Mention]:
    pattern = _pattern(value)
    part = ""
    for number, line in enumerate(text.split("\n"), start=1):
        if heading := _PART.match(line):
            part = heading[1][0].lower() + heading[1][1:]
        if not pattern.search(line):
            continue
        cell = _CELL.fullmatch(line)
        if cell:
            yield Mention(cell[1], cell[2][:_LONGEST_LINE])
        else:
            yield Mention(part or f"line {number}", line.strip()[:_LONGEST_LINE])


def mentioned(text: str, value: str) -> bool:
    return _pattern(value).search(text) is not None


def _pattern(value: str) -> re.Pattern[str]:
    """`104` is found in "104 buses" and not in "1,104" or "104.5"."""
    parts = []
    position = 0
    value = " ".join(value.split())
    for number in _NUMBER.finditer(value):
        parts.append(re.escape(value[position : number.start()]))
        parts.append(_number(number.group()))
        position = number.end()
    parts.append(re.escape(value[position:]))
    body = "".join(parts).replace(r"\ ", r"\s+")
    return re.compile(rf"(?<![\w])(?<!\d[.,]){body}(?![.,]?\d)(?!\w)", re.IGNORECASE)


def _number(written: str) -> str:
    """The same number with any separator between its thousands, or none."""
    grouped = re.fullmatch(r"([-−]?)(\d{1,3}(?:[,.\u00a0\u202f’' ]\d{3})+)((?:[.,]\d+)?)", written)
    plain = re.fullmatch(r"([-−]?)(\d+)((?:[.,]\d+)?)", written)
    match = grouped or plain
    if match is None:
        return re.escape(written)
    digits = re.sub(r"\D", "", match[2])
    head = len(digits) % 3 or 3
    groups = [digits[:head], *(digits[at : at + 3] for at in range(head, len(digits), 3))]
    sign = "[-−]" if match[1] else ""
    return sign + r"[,.\u00a0\u202f’' ]?".join(groups) + re.escape(match[3])
