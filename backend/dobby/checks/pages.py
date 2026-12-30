"""Looking at rendered pages, as images."""

import io
from dataclasses import dataclass

from PIL import Image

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


def _any_ink(level: int) -> int:
    return 255 if level > 20 else 0
