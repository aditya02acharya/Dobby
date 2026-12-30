"""Prepares HTML that the agent built itself: one page, or the pages of a site."""

import re
from html import escape

from .label import Label
from .notes import SourceNotes
from .numbered import numbered
from .page import notes_list, reference

NOTES_HEADING = "Notes and sources"
_MARKER = re.compile(r"\s?\[\^c(\d{1,9})\]")
_NOT_WORDS = re.compile(
    r"(<!--.*?-->|<(script|style|title|textarea|template)\b.*?</\2\s*>|<[^>]*>)",
    re.IGNORECASE | re.DOTALL,
)
_DRAWING = re.compile(r"<(/?)svg\b", re.IGNORECASE)
_BODY = re.compile(r"<body\b[^>]*>", re.IGNORECASE)
_BODY_END = re.compile(r"</body\s*>(?!.*</body)", re.IGNORECASE | re.DOTALL)
_NOTES_LOOK = (
    "max-width:46rem;margin:3rem auto 0;padding:1.5rem 1.25rem;font-size:.9rem;line-height:1.5;"
    "color:#1c1f24;background:#fff"
)
_LABEL_LOOK = (
    "padding:.7rem 1.25rem;font:15px/1.4 system-ui,sans-serif;color:#1c1f24;background:#fff;"
    "border-bottom:3px solid #1c1f24"
)


def finished_page(html: str, notes: SourceNotes, label: Label | None) -> str:
    """Markers become links to the notes at the end. Scripts and attributes stay as they are."""
    parts = []
    position = 0
    referred: set[int] = set()
    in_drawing = False  # SVG ends at the first HTML element inside it, and a link would be one
    for tag in _NOT_WORDS.finditer(html):
        between = html[position : tag.start()]
        parts.append(
            numbered(between, notes) if in_drawing else _with_links(between, notes, referred)
        )
        kept = tag.group()
        if drawing := _DRAWING.match(kept):
            in_drawing = not drawing[1] and not kept.endswith("/>")
        parts.append(_MARKER.sub("", kept) if (tag[2] or "").lower() == "title" else kept)
        position = tag.end()
    parts.append(_with_links(html[position:], notes, referred))
    written = "".join(parts)
    if notes.used:
        section = (
            f'<section aria-label="{NOTES_HEADING}" style="{_NOTES_LOOK}">'
            f"<h2>{NOTES_HEADING}</h2>{notes_list(notes.used)}</section>"
        )
        end = _BODY_END.search(written)
        place = end.start() if end else len(written)
        written = f"{written[:place]}{section}\n{written[place:]}"
    if label:
        lines = "".join(f"<div>{escape(line)}</div>" for line in label.lines)
        banner = f'<div role="note" style="{_LABEL_LOOK}">{lines}</div>'
        start = _BODY.search(written)
        place = start.end() if start else _after_doctype(written)
        written = f"{written[:place]}{banner}{written[place:]}"
    return written


def _with_links(text: str, notes: SourceNotes, referred: set[int]) -> str:
    def link(match: re.Match[str]) -> str:
        number = notes.number(int(match[1]))
        first = number not in referred
        referred.add(number)
        return reference(number, first=first)

    return _MARKER.sub(link, text)


def _after_doctype(html: str) -> int:
    doctype = re.match(r"\s*<!doctype[^>]*>", html, re.IGNORECASE)
    return doctype.end() if doctype else 0
