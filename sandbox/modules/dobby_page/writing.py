"""One file that needs no internet, from a body of HTML, a function, records and sources."""

import re
import subprocess
import sys
from collections.abc import Mapping
from html import escape
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup, Tag
from dobby_check.drawings import refuse_broken_drawings

from .blocks import block
from .working_out import Work, worked_out

_HEAD = """<!doctype html><html lang="{lang}"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>
<link rel="stylesheet" href="shelf/dobby.css"><script src="shelf/dobby.js"></script>
"""
_LONGEST_TITLE = 80


def page(
    path: str | Path,
    body: str,
    *,
    work: Work | None = None,
    records: Mapping[str, Any] | None = None,
    sources: Mapping[str, Mapping[str, str]] | None = None,
    lang: str = "en",
) -> None:
    """Writes the file, or raises a ValueError that says what would not work in it."""
    if found := re.search(r"<(?:html|head|body)\b|shelf/dobby\.\w+", body, re.IGNORECASE):
        raise ValueError(f"page() writes {found[0]} itself. Give it what stands inside <body>.")
    html = BeautifulSoup(body, "lxml")
    if html.h1 is None or not (html.h1.get_text(strip=True) or html.h1.find("output")):
        raise ValueError("The page has no <h1>. Begin <main> with one that says the answer.")
    refuse_broken_drawings((tag.name, tag.attrs) for tag in html.select("svg, svg *"))
    blocks = dict(records or {})
    if sources:
        if "sources" in blocks:
            raise ValueError("Give the sources once, and not as a record too.")
        blocks["sources"] = sources
    for name in blocks:
        if html.find(id=name):
            raise ValueError(
                f"The id {name} stands in the page already. Name the record otherwise."
            )
    parts = [body, *(block(name, value) for name, value in blocks.items())]
    if work:
        parts.append(worked_out(html, work))
    title = escape(_title(html.h1) or Path(path).stem)
    text = _HEAD.format(lang=escape(lang), title=title) + "\n".join(parts)
    _write(Path(path), text.encode())


def _title(headline: Tag) -> str:
    """The words that always stand in the headline. The browser never changes the title."""
    for changing in headline.select("output, [data-when]"):
        changing.decompose()
    return " ".join(headline.get_text(" ").split())[:_LONGEST_TITLE]


def _write(path: Path, page: bytes) -> None:
    path.write_bytes(page)
    command = [sys.executable, str(Path(sys.prefix, "bin", "inline-libs")), str(path)]
    done = subprocess.run(command, capture_output=True, text=True, check=False)
    if done.returncode:
        path.unlink()  # half a page looks like a whole one
        raise ValueError((done.stdout + done.stderr).strip())
    print(done.stdout, end="")
