"""What code can see in a finished picture: words that are cut off, covered, faint or tiny."""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from itertools import batched, combinations, product
from math import ceil

from PIL import Image

from .box import Box
from .fonts import installed, missing
from .rendering import Browser

_FAINT = 3.0
_FAINT_SHARE = 0.15
_PHONE = 360
_TINY = 8.5
_COVERED = 0.12
_TOUCHING = 0.15
_ANY_FONT = {"serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui"}

# Each letter has its own box, as words can be turned or run along a curve.
_READ_WORDS = """() => [...document.querySelectorAll('svg text')]
  .flatMap(text => {
    const parts = [...text.querySelectorAll('tspan')];
    const hasOwn = [...text.childNodes].some(each => each.nodeType === 3 && each.data.trim());
    return hasOwn || !parts.length ? [text] : parts;
  })
  .filter(line => line.getNumberOfChars() && line.textContent.trim())
  .map(line => {
    const text = line.closest('text'), style = getComputedStyle(line), at = line.getScreenCTM();
    const scale = Math.hypot(at.a, at.b), size = parseFloat(style.fontSize) * scale;
    const letters = [];
    let covered = 0;
    for (let i = 0; i < line.getNumberOfChars(); i++) {
      const box = line.getExtentOfChar(i);
      if (!box.width) continue;
      const middle = new DOMPoint(box.x + box.width / 2, box.y + box.height / 2)
        .matrixTransform(at);
      letters.push([middle.x, middle.y, Math.min(box.width * scale, size)]);
      const top = document.elementFromPoint(middle.x, middle.y);
      if (top && !top.closest('text') && text.compareDocumentPosition(top) & 4) covered++;
    }
    return {words: line.textContent.trim().replace(/\\s+/g, ' '), letters, size,
      covered: covered / Math.max(letters.length, 1), fill: style.fill,
      edged: style.stroke !== 'none'};
  })"""
_READ_FONTS = """() => [...document.querySelectorAll('svg text, svg text *')].map(each => {
  const {fontFamily, fontWeight} = getComputedStyle(each);
  const own = [...each.childNodes].filter(child => child.nodeType === 3);
  return [fontFamily, Number(fontWeight) >= 600, own.map(child => child.data).join('')];
})"""


@dataclass(frozen=True, slots=True)
class _Line:
    words: str
    letters: list[tuple[float, float, float]]
    """The middle of each letter, and its width."""
    size: float
    covered: float
    fill: str
    edged: bool

    @property
    def boxes(self) -> list[Box]:
        """Each letter without the free space that a font keeps above and below."""
        high = self.size * 0.8
        return [Box(x - wide / 2, y - high / 2, wide, high) for x, y, wide in self.letters]


def used_fonts(browser: Browser) -> dict[str, str]:
    """Each font of the picture, such as "Lato:bold", with the words that are set in it."""
    used: dict[str, str] = {}
    for families, bold, words in browser.page.evaluate(_READ_FONTS):
        family = families.partition(",")[0].strip(" '\"")
        if words.strip() and family not in _ANY_FONT:
            font = f"{family}:bold" if bold else family
            used[font] = used.get(font, "") + words
    return used


def faults(browser: Browser, sheet: Box, *, printed: bool) -> list[str]:
    """One sentence for each fault, which says what to do about it."""
    lines = [_Line(**line) for line in browser.page.evaluate(_READ_WORDS)]
    if not lines:
        return []
    hidden = browser.page.add_style_tag(content="svg text{visibility:hidden!important}")
    behind = browser.picture()
    hidden.evaluate("style => style.remove()")
    found = [
        *_without_font(used_fonts(browser)),
        *_outside(lines, sheet),
        *_overlapping(lines),
        *_covered(lines),
        *_faint(lines, behind, behind.width / sheet.width),
    ]
    return found if printed else [*found, *_tiny(lines, sheet)]


def contrast(one: str, other: str) -> float:
    """From 1 (the same) to 21 (black on white), for two colours as `#rrggbb`."""
    darker, lighter = sorted((_luminance(one), _luminance(other)))
    return (lighter + 0.05) / (darker + 0.05)


def _luminance(colour: str) -> float:
    parts = (int(colour[at : at + 2], 16) / 255 for at in (1, 3, 5))
    red, green, blue = (p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _without_font(used: dict[str, str]) -> Iterator[str]:
    for font, words in sorted(used.items()):
        if not installed(font):
            yield (
                f"The font '{font}' is not there, so another is shown. "
                "Choose one from `fc-list : family`."
            )
        elif letters := missing(font, words):
            yield (
                f"The font '{font}' has no {letters[:20]}, so another is shown. "
                f"Choose one from `fc-list :charset={ord(letters[0]):x} family`."
            )


def _outside(lines: list[_Line], sheet: Box) -> Iterator[str]:
    for line in lines:
        if any(
            box.x < 0 or box.y < 0 or box.right > sheet.width or box.bottom > sheet.height
            for box in line.boxes
        ):
            yield f"'{line.words}' runs over the edge of the sheet."


def _overlapping(lines: list[_Line]) -> Iterator[str]:
    for one, other in combinations(lines, 2):
        if any(_touch(a, b) for a, b in product(one.boxes, other.boxes)):
            yield f"'{one.words}' and '{other.words}' overlap. Give each its own box."


def _touch(a: Box, b: Box) -> bool:
    wide = min(a.right, b.right) - max(a.x, b.x)
    high = min(a.bottom, b.bottom) - max(a.y, b.y)
    return wide > 0 and high > _TOUCHING * min(a.height, b.height)


def _covered(lines: list[_Line]) -> Iterator[str]:
    for line in lines:
        if line.covered > _COVERED:
            yield f"'{line.words}' lies partly under something that is drawn later. Add it last."


def _faint(lines: list[_Line], behind: Image.Image, scale: float) -> Iterator[str]:
    for line in lines:
        fill = _hex(line.fill)
        if line.edged or fill is None:
            continue
        grounds = (_faint_ground(fill, box, behind, scale) for box in line.boxes)
        if ground := next(filter(None, grounds), None):
            yield (
                f"'{line.words}' is hard to read: {fill} on {ground}. "
                "Change its colour or place, or give it an edge."
            )


def _faint_ground(fill: str, box: Box, behind: Image.Image, scale: float) -> str | None:
    """A colour behind this letter on which it can hardly be seen, if there is enough of it."""
    left, top = max(round(box.x * scale), 0), max(round(box.y * scale), 0)
    right = min(ceil(box.right * scale), behind.width)
    bottom = min(ceil(box.bottom * scale), behind.height)
    if right <= left or bottom <= top:
        return None
    small = behind.crop((left, top, right, bottom)).resize((8, 8), Image.Resampling.BOX)
    grounds = [_hex_of(pixel) for pixel in batched(small.tobytes(), 3, strict=True)]
    faint = [ground for ground in grounds if contrast(fill, ground) < _FAINT]
    return faint[0] if len(faint) > _FAINT_SHARE * len(grounds) else None


def _tiny(lines: list[_Line], sheet: Box) -> Iterator[str]:
    needed = _TINY * sheet.width / _PHONE
    tiny = [f"'{line.words}'" for line in lines if line.size < needed]
    if tiny:
        yield (
            f"Too small to read on a phone: {', '.join(tiny)}. "
            f"Leave it out, or make it at least {ceil(needed)} high."
        )


def _hex(colour: str) -> str | None:
    if not colour.startswith("rgb("):
        return None
    return _hex_of([int(part) for part in colour[4:-1].split(",")])


def _hex_of(parts: Iterable[int]) -> str:
    return "#" + "".join(f"{part:02x}" for part in parts)
