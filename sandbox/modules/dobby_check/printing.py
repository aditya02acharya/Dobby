"""Prints a page the way its reader will, and shows the sheets that come out."""

import subprocess
from pathlib import Path

from playwright.sync_api import Page
from pypdf import PdfReader

_MOST_SHEETS = 8  # that are shown
_DOTS_PER_INCH = 80


def print_sheets(page: Page, path: Path) -> list[Path]:
    """Writes the PDF and a picture of each sheet beside it."""
    # A browser without a window prints on letter paper unless it is told otherwise.
    page.pdf(path=path, format="A4", prefer_css_page_size=True, print_background=True)
    for old in path.parent.glob(f"{path.stem}-*.png"):
        old.unlink()  # a sheet that is no longer there would be looked at too
    size = ["-r", str(_DOTS_PER_INCH), "-l", str(_MOST_SHEETS)]
    subprocess.run(["pdftoppm", "-png", *size, path, path.with_suffix("")], check=True)
    return sorted(path.parent.glob(f"{path.stem}-*.png"))


def said_of(path: Path) -> str:
    """How many sheets it has, and how large they are."""
    sheets = PdfReader(path).pages
    wide, high = (round(float(side) / 72 * 25.4) for side in sheets[0].mediabox[2:])
    return f"{path}, {len(sheets)} sheet{'s' * (len(sheets) != 1)} of {wide} by {high} mm"
