"""Colours and fonts of exported files: Dobby's own, or those of a file that somebody gave.

The fonts are those that Office installs on every computer. The sandbox has replacements with the
same widths, so that lines and pages break in the preview where they break for the recipient.
"""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from dobby.contract import Look

from .shades import contrast, mixed, parts_of

TEXT_FONT = "Cambria"
HEADING_FONT = "Calibri"
CODE_FONT = "Courier New"

INK = "1C1F24"
QUIET = "5B626D"
RULE = "C9CED6"
FAINT = "F3F5F7"
ACCENT = "0B5C8C"

# In this order, neighbours stay apart for people with colour-blindness, and each has a contrast
# of at least 3:1 against white. Checked by calculation; run the check again after any change.
SERIES = ("0A6EA8", "D96A12", "0A9A86", "8A4FD0", "A98200", "D1457F")

_READABLE, _VISIBLE = 4.5, 3.0  # contrast: WCAG 2 for text, and for marks of a chart
_APART = 60  # between two colours that are told apart, of the 441 between black and white
_TINTS = (0.6, 0.4)  # of the colours there are, when a chart needs more


@dataclass(frozen=True)
class Palette:
    """What charts, tables and small words are drawn with."""

    font: str
    ink: str
    quiet: str
    rule: str
    grid: str
    faint: str
    accent: str
    paper: str
    series: Sequence[str]


OWN = Palette(HEADING_FONT, INK, QUIET, RULE, "E4E7EB", FAINT, ACCENT, "FFFFFF", SERIES)


@dataclass(frozen=True)
class Pattern:
    """A look that somebody gave, with the emptied file it stands in."""

    look: Look
    base: bytes

    @property
    def is_word(self) -> bool:
        return self.look.kind == "word"

    @property
    def fills(self) -> bool:
        """Its own layouts are used, and not only its colours."""
        return self.look.way == "fill"


def palette_from(accents: Sequence[str], ink: str, paper: str, font: str) -> Palette:
    readable = (each for each in accents if contrast(each, paper) >= _READABLE)
    return Palette(
        font=font,
        ink=ink,
        quiet=_quieter(ink, paper),
        rule=mixed(ink, paper, 0.25),
        grid=mixed(ink, paper, 0.12),
        faint=mixed(ink, paper, 0.05),
        accent=next(readable, ink),
        paper=paper,
        series=_series(accents, ink, paper),
    )


def colours_of(look: Look) -> dict[str, str]:
    """By their names in the theme, such as "accent1"."""
    return {each.name: each.value.removeprefix("#") for each in look.colours}


def accents_of(colours: dict[str, str]) -> list[str]:
    """The brand's own. In Word documents they often stand only in the headings."""
    return [
        value for name, value in colours.items() if name.startswith(("title", "heading", "accent"))
    ]


def _quieter(ink: str, paper: str) -> str:
    softer = mixed(ink, paper, 0.75)
    return softer if contrast(softer, paper) >= _READABLE else ink


def _series(accents: Sequence[str], ink: str, paper: str) -> list[str]:
    """Six that stand out from the paper and from each other, the brand's own first."""
    found: list[str] = []
    for colour in _candidates([each for each in accents if contrast(each, paper) >= _VISIBLE], ink):
        if contrast(colour, paper) >= _VISIBLE and all(_apart(colour, each) for each in found):
            found.append(colour)
    return [found[index % len(found)] for index in range(len(SERIES))] if found else [*SERIES]


def _candidates(accents: Sequence[str], ink: str) -> Iterator[str]:
    yield from accents
    for share in _TINTS:
        yield from (mixed(each, ink, share) for each in accents)
    yield ink


def _apart(one: str, other: str) -> bool:
    steps = zip(parts_of(one), parts_of(other), strict=True)
    return sum((a - b) ** 2 for a, b in steps) ** 0.5 >= _APART
