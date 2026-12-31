"""The sheet that is drawn on, and how it is handed over."""

import base64
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree

from dobby_check.drawings import refuse_broken_drawings
from PIL import Image, ImageOps

from .box import Box
from .fonts import face_rule, installed
from .inspection import faults, used_fonts
from .lettering import Lettering, lettering
from .rendering import Browser

_SCREENS = {
    "square": (1080, 1080),
    "tall": (1080, 1350),
    "phone": (1080, 1920),
    "wide": (1600, 900),
}
_UPRIGHT_MM = {
    "a5": (148, 210),
    "a4": (210, 297),
    "a3": (297, 420),
    "a2": (420, 594),
    "letter": (215.9, 279.4),
    "tabloid": (279.4, 431.8),
}
_PAPER_MM = _UPRIGHT_MM | {
    f"{name}-wide": (high, wide) for name, (wide, high) in _UPRIGHT_MM.items()
}
_SHORT_SIDE = 1000  # of every paper, in units of the drawing
_DOTS_PER_MM = 300 / 25.4
_MOST_DOTS = 5000  # along the long side: a larger sheet is looked at from further away


def _units(wide: float, high: float) -> tuple[int, int]:
    each = _SHORT_SIDE / min(wide, high)
    return round(wide * each), round(high * each)


SIZES = _SCREENS | {name: _units(*size) for name, size in _PAPER_MM.items()}
_WITH_WORDS = {"text", "tspan", "textPath", "style", "title", "desc", "a"}


class Picture:
    def __init__(
        self, size: str | tuple[int, int] = "square", ground: str | None = "#ffffff"
    ) -> None:
        """`ground` is the colour of the sheet, or None for a picture that is cut out."""
        if isinstance(size, str) and size not in SIZES:
            raise ValueError(f"There is no size '{size}'. Choose from: {', '.join(SIZES)}.")
        self.width, self.height = SIZES[size] if isinstance(size, str) else size
        self._paper_mm = _PAPER_MM.get(size) if isinstance(size, str) else None
        self._cut_out = ground is None
        self._parts: list[str] = []
        if ground:
            self.add(f'<rect width="{self.width}" height="{self.height}" fill="{ground}"/>')

    @property
    def sheet(self) -> Box:
        return Box(0, 0, self.width, self.height)

    def add(self, svg: str) -> None:
        """Any SVG, over what is there already."""
        self._parts.append(svg)

    def text(
        self,
        words: str,
        box: Box,
        font: str,
        fill: str,
        *,
        edge: str | None = None,
        align: str = "middle",
        size: float | None = None,
    ) -> Lettering:
        """Words as large as the box allows. Returns where they are and how large."""
        set_words = lettering(words, box, font=font, fill=fill, edge=edge, align=align, size=size)
        self.add(set_words.svg)
        return set_words

    def image(self, image: Path | str | Image.Image, box: Box | None = None) -> None:
        """A photo, or what numpy made, cut to fill the box (or the sheet)."""
        box = box or self.sheet
        opened = image if isinstance(image, Image.Image) else Image.open(image)
        kind = "PNG" if opened.has_transparency_data else "JPEG"
        fitted = ImageOps.exif_transpose(opened).convert("RGBA" if kind == "PNG" else "RGB")
        fitted = ImageOps.fit(fitted, (round(box.width * 1.5), round(box.height * 1.5)))
        packed = BytesIO()
        fitted.save(packed, kind, quality=92)
        data = base64.b64encode(packed.getvalue()).decode()
        self.add(
            f'<image x="{box.x}" y="{box.y}" width="{box.width}" height="{box.height}" '
            f'href="data:image/{kind.lower()};base64,{data}"/>'
        )

    @property
    def svg(self) -> str:
        """The drawing, for a machine that has its fonts."""
        svg = self._sheet_with("".join(self._parts))
        root = _parsed(svg)
        _refuse_loose_words(root)
        _refuse_what_stays_behind(root)
        refuse_broken_drawings((_kind(each), each.attrib) for each in root.iter())
        return svg

    def save(self, *paths: Path | str) -> list[str]:
        """Writes .png, .jpg, .webp, .svg or .pdf, and says what is wrong with the picture."""
        svg = self.svg
        with Browser(self.width, self.height, self._dots()) as browser:
            browser.show(svg)
            found = faults(browser, self.sheet, printed=self._paper_mm is not None)
            for path in map(Path, paths):
                match path.suffix.lower():
                    case ".svg":
                        path.write_text(self._with_fonts(used_fonts(browser)), encoding="utf-8")
                    case ".pdf":
                        browser.print_to(path, self._wide_mm())
                    case ending:
                        transparent = self._cut_out and ending not in (".jpg", ".jpeg")
                        browser.picture(transparent=transparent).save(path, quality=92)
        for fault in found:
            print("MEND:", fault)
        print("LOOK AT:", ", ".join(map(str, paths)))
        return found

    def _dots(self) -> float:
        """Pixels for each unit."""
        if self._paper_mm is None:
            return 1
        long_mm = max(self._paper_mm)
        dots = min(long_mm * _DOTS_PER_MM, _MOST_DOTS) / max(self.width, self.height)
        return round(dots, 2)  # else the short side ends within a pixel, and has a pale edge

    def _wide_mm(self) -> float:
        """What has no paper of its own is printed as wide as A4."""
        wide, _ = self._paper_mm or _PAPER_MM["a4" if self.width < self.height else "a4-wide"]
        return wide

    def _sheet_with(self, content: str) -> str:
        return (
            '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'width="{self.width}" height="{self.height}" '
            f'viewBox="0 0 {self.width} {self.height}">{content}</svg>'
        )

    def _with_fonts(self, used: dict[str, str]) -> str:
        """The drawing with the letters of its fonts inside."""
        rules = "".join(face_rule(font, used[font]) for font in filter(installed, used))
        return self._sheet_with(f"<style>{rules}</style>{''.join(self._parts)}")


def _parsed(svg: str) -> ElementTree.Element:
    try:
        return ElementTree.fromstring(svg)
    except ElementTree.ParseError as error:
        line, column = error.position
        near = svg.splitlines()[line - 1][max(column - 60, 0) : column + 20]
        raise ValueError(f"The SVG is broken: {error.msg}, near: {near}") from error


def _kind(element: ElementTree.Element) -> str:
    return element.tag.rpartition("}")[2]


def _refuse_loose_words(root: ElementTree.Element) -> None:
    """A browser passes over loose words without a sign, such as the `d` of a path on its own."""
    for element in root.iter():
        if _kind(element) in _WITH_WORDS:
            continue
        for loose in (element.text, *(child.tail for child in element)):
            if loose and loose.strip():
                raise ValueError(
                    f"This stands outside any element, so it is not drawn: '{loose.strip()[:60]}'. "
                    'A path is <path d="…"/>, words are <text>.'
                )


def _refuse_what_stays_behind(root: ElementTree.Element) -> None:
    """A file beside the drawing is not in it, and a browser leaves it out without a sign."""
    for element in root.iter():
        for name, value in element.attrib.items():
            if name.rpartition("}")[2] != "href" or _kind(element) == "a":
                continue
            if not value.strip().startswith(("data:", "#")):
                raise ValueError(
                    f"{value[:60]} is not inside the picture, so it is not drawn. "
                    "Put a photo in with picture.image(path, box)."
                )
