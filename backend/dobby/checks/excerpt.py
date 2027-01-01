"""What a model needs to see of a long work: its headings, how each part begins, and the paragraphs
that something was found in."""

import re
from collections.abc import Sequence
from itertools import batched

_LEFT_OUT = "[…]"
_LONGEST = 2_000  # characters of one piece. A table or a program has no paragraphs
_PARAGRAPH = re.compile(r".+?(?:\n\s*\n|\Z)", re.DOTALL)


def excerpt(text: str, places: Sequence[str], room: int) -> str:
    """The whole text if there is room for it. `places` are words of it."""
    if len(text) <= room:
        return text
    pieces = [piece for each in _PARAGRAPH.findall(text) for piece in _cut(each)]
    headings = {number for number, each in enumerate(pieces) if each.lstrip().startswith("#")}
    found = {
        number
        for number, each in enumerate(pieces)
        if any(words and (words in each or each.strip() in words) for words in places)
    }
    begins = {0} | {number + 1 for number in headings if number + 1 < len(pieces)}
    kept: set[int] = set()
    for group in (found, headings, begins, range(len(pieces))):
        for number in sorted(group):
            if number not in kept and len(pieces[number]) <= room:
                room -= len(pieces[number])
                kept.add(number)
    parts, last = [], -1
    for number in [*sorted(kept), len(pieces)]:
        if number > last + 1:
            parts.append(f"{_LEFT_OUT}\n\n")
        parts += pieces[number : number + 1]
        last = number
    return "".join(parts).rstrip()


def _cut(paragraph: str) -> list[str]:
    """At the ends of lines where that is possible."""
    pieces = [""]
    for line in paragraph.splitlines(keepends=True):
        for part in map("".join, batched(line, _LONGEST, strict=False)):
            if len(pieces[-1]) + len(part) > _LONGEST:
                pieces.append("")
            pieces[-1] += part
    return pieces
