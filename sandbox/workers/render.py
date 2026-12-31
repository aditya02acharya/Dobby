"""Turns a file into a PDF and one PNG per page, which is what a recipient would see."""

import html
import json
import math
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import quote

from markdown_it import MarkdownIt
from mdit_py_plugins.footnote import footnote_plugin
from mdit_py_plugins.tasklists import tasklists_plugin
from offline import OfflineSite, chromium, new_page
from PIL import Image, ImageOps, ImageSequence, UnidentifiedImageError
from playwright.sync_api import TimeoutError as BrowserTimeout
from pypdf import PdfReader
from pypdf.errors import PyPdfError
from report import Unusable, answer

_MAX_SIDE = 6000  # pixels
_LOAD_MS = 20_000
_OFFICE = (
    "docx docm dotx dotm doc odt rtf pptx pptm potx potm ppsx ppsm ppt odp "
    "xlsx xlsm xls ods csv tsv"
)
_IMAGES = (b"\x89PNG\r\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a", b"II*\x00", b"MM\x00*")
_PAGE_STYLE = """
@page { size: A4; margin: 20mm 18mm }
body { font: 11pt/1.55 Inter, 'Noto Sans', sans-serif; color: #1a1a1a; overflow-wrap: anywhere }
h1, h2, h3, h4 { line-height: 1.25; break-after: avoid }
table { border-collapse: collapse; margin: 1em 0 } tr { break-inside: avoid }
th, td { border: 1px solid #bbb; padding: .35em .6em; text-align: left; vertical-align: top }
pre { background: #f5f5f5; padding: .8em; white-space: pre-wrap }
code { font: .9em 'DejaVu Sans Mono', monospace } img { max-width: 100% }
blockquote { border-left: 3px solid #ccc; margin-left: 0; padding-left: 1em; color: #444 }
"""
_SVG_SIZE = """() => {
  const box = document.querySelector('img').getBoundingClientRect();
  return [box.width, box.height];
}"""


def render(request: dict[str, Any], out: Path) -> dict[str, Any]:
    source, root = Path(request["source"]), Path(request["root"])
    engine, make = _ENGINES.get(_ending(source), (None, None))
    if engine is None or make is None:
        kinds = " ".join(sorted(_ENGINES))
        raise Unusable(f"Files of type {source.suffix or 'unknown'} cannot be shown as pages. "
                       f"These can: {kinds}")  # fmt: skip
    notes = make(source, root, out)
    total = _count_pages(out / "document.pdf")
    first = request["first_page"]
    last = min(total, first + request["max_pages"] - 1)
    if first > total:
        raise Unusable(f"It has {total} pages, so there is no page {first}.")
    if engine != "pillow":
        _draw_pages(out, request["dpi"], first, last)
    images = sorted(out.glob("page-*.png"))
    images = images[first - 1 : last] if engine == "pillow" else images
    if first == 1 and len(images) < total:
        notes.append(f"Only the first {len(images)} of {total} pages were drawn.")
    pages = []
    for number, path in enumerate(images, first):
        with Image.open(path) as image:
            pages.append(
                {"name": path.name, "number": number, "width": image.width, "height": image.height}
            )
    return {"pages": pages, "page_count": total, "engine": engine, "notes": notes}


def _ending(source: Path) -> str:
    """By its first bytes where they say it: a photograph is often called scan.pdf."""
    with source.open("rb") as file:
        start = file.read(1024)
    if start.startswith(_IMAGES) or (start.startswith(b"RIFF") and start[8:12] == b"WEBP"):
        return ".png"
    return ".pdf" if start.startswith(b"%PDF-") else source.suffix.lower()


def _from_pdf(source: Path, root: Path, out: Path) -> list[str]:
    shutil.copyfile(source, out / "document.pdf")
    return []


def _from_office(source: Path, root: Path, out: Path) -> list[str]:
    steps = out / "office"
    steps.mkdir()
    office = Path(__file__).with_name("office.py")
    request = json.dumps({"do": "pdf", "source": str(source), "out": str(steps)})
    subprocess.run(["/usr/bin/python3", office], input=request, text=True, check=True)
    report = json.loads((steps / "report.json").read_text())
    if "error" in report:
        raise Unusable(report["error"])
    (steps / "document.pdf").rename(out / "document.pdf")
    shutil.rmtree(steps)
    return report["notes"]


def _from_html(source: Path, root: Path, out: Path) -> list[str]:
    return _print(OfflineSite(root), source, out)


def _from_markdown(source: Path, root: Path, out: Path) -> list[str]:
    parser = MarkdownIt("gfm-like", {"linkify": False}).use(footnote_plugin).use(tasklists_plugin)
    return _print_generated(parser.render(_read_text(source)), source, root, out)


def _from_text(source: Path, root: Path, out: Path) -> list[str]:
    return _print_generated(f"<pre>{html.escape(_read_text(source))}</pre>", source, root, out)


def _from_svg(source: Path, root: Path, out: Path) -> list[str]:
    path = source.relative_to(root).as_posix()
    page = f'<style>body{{margin:0}}img{{display:block}}</style><img src="/{quote(path)}">'
    site = OfflineSite(root, generated={"drawing.html": page})
    with chromium() as browser:
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        site.attach(context)
        view = new_page(context)
        view.goto(site.url("drawing.html"), wait_until="load")
        width, height = view.evaluate(_SVG_SIZE)
        if not width or not height or not view.evaluate("document.images[0].naturalWidth"):
            raise Unusable("The browser could not draw this SVG. Check that it is valid XML.")
        view.pdf(
            path=out / "document.pdf",
            width=f"{math.ceil(width)}px",
            height=f"{math.ceil(height)}px",
            print_background=True,
            page_ranges="1",
        )
    return _offline_notes(site)


def _from_image(source: Path, root: Path, out: Path) -> list[str]:
    try:
        picture = Image.open(source)
    except UnidentifiedImageError as error:
        raise Unusable("This is not an image, or it is damaged.") from error
    frames = []
    with picture as image:
        # A TIFF holds pages; a GIF holds moments of one picture.
        wanted = ImageSequence.Iterator(image) if image.format == "TIFF" else [image]
        for number, frame in enumerate(wanted, 1):
            upright = ImageOps.exif_transpose(frame).convert("RGBA")
            upright.thumbnail((_MAX_SIDE, _MAX_SIDE))
            flat = Image.new("RGB", upright.size, "white")
            flat.paste(upright, mask=upright.getchannel("A"))
            flat.save(out / f"page-{number:04}.png")
            frames.append(flat)
    frames[0].save(out / "document.pdf", save_all=True, append_images=frames[1:])
    return []


def _print_generated(body: str, source: Path, root: Path, out: Path) -> list[str]:
    path = source.relative_to(root).as_posix()
    page = f"<!doctype html><meta charset=utf-8><style>{_PAGE_STYLE}</style>{body}"
    return _print(OfflineSite(root, generated={path: page}), source, out)


def _print(site: OfflineSite, source: Path, out: Path) -> list[str]:
    notes = []
    with chromium() as browser:
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        site.attach(context)
        page = new_page(context)
        try:
            page.goto(site.url(source.relative_to(site.root).as_posix()), timeout=_LOAD_MS)
            page.wait_for_load_state("networkidle", timeout=5000)
        except BrowserTimeout:
            notes.append("The page was still loading when it was printed.")
        page.pdf(
            path=out / "document.pdf",
            format="A4",
            prefer_css_page_size=True,
            print_background=True,
        )
    return notes + _offline_notes(site)


def _offline_notes(site: OfflineSite) -> list[str]:
    reasons = {"offline": "Not loaded, the sandbox is offline", "missing": "Not in the workspace"}
    return [f"{reasons[failure['reason']]}: {failure['url']}" for failure in site.failures[:20]]


def _read_text(source: Path) -> str:
    return source.read_text(encoding="utf-8-sig", errors="replace")


def _count_pages(document: Path) -> int:
    try:
        return len(PdfReader(document).pages)
    except (PyPdfError, OSError, ValueError) as error:
        raise Unusable(f"The PDF could not be read: {error}") from error


def _draw_pages(out: Path, dpi: int, first: int, last: int) -> None:
    pages = PdfReader(out / "document.pdf").pages[first - 1 : last]
    longest = max(max(float(page.mediabox.width), float(page.mediabox.height)) for page in pages)
    dpi = max(10, min(dpi, int(_MAX_SIDE / longest * 72)))
    drawn = subprocess.run(
        [
            *("pdftoppm", "-png", "-r", str(dpi), "-f", str(first), "-l", str(last)),
            *(out / "document.pdf", out / "page"),
        ],
        capture_output=True,
        text=True,
    )
    if not any(out.glob("page-*.png")):
        raise Unusable(f"The pages could not be drawn: {drawn.stderr.strip()[:500]}")


type _Make = Callable[[Path, Path, Path], list[str]]


def _engines() -> dict[str, tuple[str, _Make]]:
    groups: list[tuple[str, _Make, str]] = [
        ("libreoffice", _from_office, _OFFICE),
        ("chromium", _from_html, "html htm"),
        ("chromium", _from_markdown, "md markdown"),
        ("chromium", _from_text, "txt log json yaml yml xml toml py sql"),
        ("chromium", _from_svg, "svg"),
        ("pillow", _from_image, "png jpg jpeg gif webp bmp tif tiff"),
        ("original", _from_pdf, "pdf"),
    ]
    return {f".{end}": (engine, make) for engine, make, ends in groups for end in ends.split()}


_ENGINES = _engines()

if __name__ == "__main__":
    answer(render)
