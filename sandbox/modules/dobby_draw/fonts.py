"""Finds installed fonts, measures words, and packs a font into an SVG.

A font is named by its family, such as "Lato", or "Lato:bold".
"""

import base64
import subprocess
from functools import cache
from io import BytesIO
from pathlib import Path

from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont
from PIL import ImageFont

_MEASURED_AT = 1000
_BOLD = ":bold"


def family(font: str) -> str:
    return font.removesuffix(_BOLD)


def weight(font: str) -> int:
    return 700 if font.endswith(_BOLD) else 400


def installed(font: str) -> bool:
    return _match(font) is not None


def missing(font: str, words: str) -> str:
    """The letters and digits that the font does not have, each once."""
    has = _opened(font).getBestCmap() or {}
    return "".join(dict.fromkeys(each for each in words if each.isalnum() and ord(each) not in has))


@cache
def measure(font: str, words: str) -> tuple[float, float, float]:
    """Width, height above the line and depth below it, of these words at size 1."""
    left, top, right, bottom = _loaded(font).getbbox(words, anchor="ls")
    return (right - left) / _MEASURED_AT, -top / _MEASURED_AT, bottom / _MEASURED_AT


def face_rule(font: str, words: str) -> str:
    """An @font-face with only the letters used, so that the SVG looks the same anywhere."""
    file = _opened(font)
    subsetter = Subsetter(Options(flavor="woff"))
    subsetter.populate(text=words)
    subsetter.subset(file)
    file.flavor = "woff"
    packed = BytesIO()
    file.save(packed)
    data = base64.b64encode(packed.getvalue()).decode()
    return (
        f"@font-face{{font-family:'{family(font)}';font-weight:{weight(font)};"
        f"src:url(data:font/woff;base64,{data})}}"
    )


@cache
def _match(font: str) -> tuple[Path, int] | None:
    """The file of the font, and its number in there. fc-match always finds something, so its
    answer is compared."""
    names, number, path = subprocess.run(
        ["fc-match", "-f", "%{family}|%{index}|%{file}", font],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split("|", 2)
    found = family(font).lower() in names.lower().split(",")
    return (Path(path), int(number) & 0xFFFF) if found else None  # above that: a cut of the font


def _file(font: str) -> tuple[Path, int]:
    found = _match(font)
    if found is None:
        weights = "Beside a family there is only ':bold'; others are families, as 'Lato Black'. "
        raise ValueError(
            f"There is no font '{font}'. {weights if ':' in font else ''}"
            "`fc-list : family` lists what there is."
        )
    return found


def _opened(font: str) -> TTFont:
    path, number = _file(font)
    return TTFont(path, fontNumber=number)


@cache
def _loaded(font: str) -> ImageFont.FreeTypeFont:
    path, number = _file(font)
    return ImageFont.truetype(path, _MEASURED_AT, number)
