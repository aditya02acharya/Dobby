"""Looking at rendered pages."""

import io
import re
from dataclasses import dataclass

import pypdf
from PIL import Image

from dobby.deliverables.exports.word import NOTES_HEADING

_DIGITS = re.compile(r"\d+")
_PAPER = 245  # grey levels above this are paper
_BLANK = 0.0002  # share of a page that has ink; a page number alone is less than this
_EDGE = 0.006  # of the width: closer to the edge than any margin


@dataclass(frozen=True)
class PageLook:
    number: int
    ink: float  # share of the page that is not paper
    cut_off: bool  # text or lines run into the right-hand edge

    @property
    def blank(self) -> bool:
        return self.ink < _BLANK


def look_at(number: int, png: bytes) -> PageLook:
    with Image.open(io.BytesIO(png)) as image:
        grey = image.convert("L")
        dark = grey.point([255 if level < _PAPER else 0 for level in range(256)])
        width, height = dark.size
        ink = dark.histogram()[255] / (width * height)
        strip = max(int(width * _EDGE), 2)
        edge = dark.crop((width - strip, 0, width, height))
        # A coloured background fills the edge from top to bottom. Text that is cut off does not.
        touched = (
            sum(edge.resize((1, height), Image.Resampling.BOX).point(_any_ink).tobytes()) / 255
        )
    return PageLook(number, ink, cut_off=0.002 < touched / height < 0.6)


def pages_of_text(pdf: bytes) -> int:
    """How many pages come before those with nothing but the source notes that Dobby adds."""
    pages = [page.extract_text().split("\n") for page in pypdf.PdfReader(io.BytesIO(pdf)).pages]
    # "Page 2 of 3" is the same furniture on every page.
    lines = [[_DIGITS.sub("0", line.strip()) for line in page if line.strip()] for page in pages]
    for index in reversed(range(len(lines))):
        if NOTES_HEADING in lines[index]:
            before = lines[index][: lines[index].index(NOTES_HEADING)]
            starts = all(line in page for line in before for page in lines)
            return max(index if starts else index + 1, 1)
    return len(pages)


def _any_ink(level: int) -> int:
    return 255 if level > 20 else 0
