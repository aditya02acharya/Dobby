"""Sets words as large as their box allows, in lines of even length."""

from dataclasses import dataclass
from html import escape

from .box import Box
from .fonts import family, measure, weight

_EDGE = 0.16  # Width of the edge around letters, as a share of their size.
_LEADING = 1.2
_ANCHORS = {"left": "start", "middle": "middle", "right": "end"}


@dataclass(frozen=True, slots=True)
class Lettering:
    svg: str
    box: Box
    """What the words really cover."""
    size: float


def lettering(
    words: str,
    box: Box,
    *,
    font: str,
    fill: str,
    edge: str | None = None,
    align: str = "middle",
    size: float | None = None,
) -> Lettering:
    """Words in a box. `size` is the largest that is allowed, a new line in `words` stays."""
    if align not in _ANCHORS:
        raise ValueError(f"align is one of {', '.join(_ANCHORS)}, not '{align}'.")
    margin = _EDGE if edge else 0.0
    size, lines = _largest(words, box, font, margin, size)
    _, above, below = measure(font, words.replace("\n", " "))
    pitch = _LEADING * (above + below) * size
    height = pitch * (len(lines) - 1) + (above + below + margin) * size
    width = max(measure(font, line)[0] for line in lines) * size + margin * size
    top = box.y + (box.height - height) / 2
    x = {
        "left": box.x + margin * size / 2,
        "middle": box.centre[0],
        "right": box.right - margin * size / 2,
    }
    first = top + (above + margin / 2) * size
    spans = "".join(
        f'<tspan x="{x[align]:.1f}" y="{first + number * pitch:.1f}">{escape(line)}</tspan>'
        for number, line in enumerate(lines)
    )
    stroke = (
        f' stroke="{edge}" stroke-width="{_EDGE * size:.1f}" '
        'stroke-linejoin="round" paint-order="stroke"'
        if edge
        else ""
    )
    svg = (
        f'<text font-family="{family(font)}" font-weight="{weight(font)}" font-size="{size:.1f}" '
        f'text-anchor="{_ANCHORS[align]}" fill="{fill}"{stroke}>{spans}</text>'
    )
    left = {"left": box.x, "middle": box.centre[0] - width / 2, "right": box.right - width}[align]
    return Lettering(svg, Box(left, top, width, height), size)


def _largest(
    words: str, box: Box, font: str, margin: float, limit: float | None
) -> tuple[float, list[str]]:
    low, high = 1.0, limit or box.height * 2
    lines = _wrapped(words, box.width / low - margin, font)
    if lines is None:
        raise ValueError(f"The box is too small for '{words}'.")
    for _ in range(18):
        size = (low + high) / 2
        tried = _wrapped(words, box.width / size - margin, font)
        if tried and _height(words, len(tried), font) + margin <= box.height / size:
            low, lines = size, tried
        else:
            high = size
    return low, _balanced(words, box.width / low - margin, font, lines)


def _height(words: str, lines: int, font: str) -> float:
    _, above, below = measure(font, words.replace("\n", " "))
    return (above + below) * (1 + _LEADING * (lines - 1))


def _wrapped(words: str, width: float, font: str) -> list[str] | None:
    """The words in lines of at most `width` at size 1; None if a single word is wider."""
    lines: list[str] = []
    for given in words.split("\n"):
        line = ""
        for word in given.split():
            if measure(font, word)[0] > width:
                return None
            longer = f"{line} {word}".strip()
            if measure(font, longer)[0] > width:
                lines.append(line)
                longer = word
            line = longer
        lines.append(line)
    return lines


def _balanced(words: str, width: float, font: str, lines: list[str]) -> list[str]:
    """The same number of lines in the narrowest width, so that no word stands alone."""
    low = 0.0
    for _ in range(12):
        middle = (low + width) / 2
        tried = _wrapped(words, middle, font)
        if tried and len(tried) == len(lines):
            width, lines = middle, tried
        else:
            low = middle
    return lines
