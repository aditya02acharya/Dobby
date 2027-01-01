"""Markdown, plain text and tables, which can hold their notes only as more text."""

import csv
import io
import re

from markdown_it import MarkdownIt

from dobby.evidence.marks import MARKER

from .label import Label
from .markup import fence_name, parse
from .notes import Note, SourceNotes
from .numbered import number_in_order, numbered
from .tree import ChartBlock, Table, words

NOTES_HEADING = "Notes and sources"
_PARSER = MarkdownIt("commonmark")


def finished_markdown(text: str, notes: SourceNotes, label: Label | None) -> str:
    """With footnotes as most Markdown programs know them, and charts as tables of their data."""
    lines = text.split("\n")  # as the parser counts them, whatever else could end a line
    written: list[str] = []
    position = 0
    for token in _PARSER.parse(text):
        if token.type not in ("fence", "code_block") or token.level or not token.map:
            continue
        if fence_name(token) == "copy":  # words like any other
            continue
        start, end = token.map
        written += [_with_footnotes(line, notes) for line in lines[position:start]]
        block = parse("\n".join(lines[start:end]))
        data = block[0] if block and isinstance(block[0], ChartBlock | Table) else None
        written += _table(data, notes) if data else lines[start:end]
        position = end
    written += [_with_footnotes(line, notes) for line in lines[position:]]
    parts = ["\n".join(written).strip()]
    if label:
        parts.insert(0, "\n".join(f"> {line}  " for line in label.lines))
    if notes.used:
        parts.append("\n\n".join(f"[^{note.number}]: {_as_markdown(note)}" for note in notes.used))
    return "\n\n".join(parts) + "\n"


def _with_footnotes(line: str, notes: SourceNotes) -> str:
    return MARKER.sub(lambda match: f"[^{notes.number(int(match[1]))}]", line)


def _table(block: ChartBlock | Table, notes: SourceNotes) -> list[str]:
    if isinstance(block, ChartBlock):
        title = f"**{block.chart.title}**" if block.chart.title else ""
        unit = f" ({block.chart.unit})" if block.chart.unit else ""
        rows = block.chart.rows
        lines = [f"{title}{unit}", ""] if title or unit else []
    else:
        rows = [
            [
                "".join(
                    s.text if s.claim is None else f"[^{notes.number(s.claim)}]" for s in cell
                ).replace("|", "\\|")
                for cell in row
            ]
            for row in block.rows
        ]
        lines = []
    head, *body = rows
    lines += [_row(head), _row(["---"] * len(head)), *(_row(row) for row in body)]
    if block.source:
        source = "".join(
            s.text if s.claim is None else f"[^{notes.number(s.claim)}]" for s in block.source
        )
        lead = "" if words(block.source).lower().startswith("source") else "Source: "
        lines += ["", f"{lead}{source}"]
    return lines


def _row(cells: list[str]) -> str:
    return f"| {' | '.join(cells)} |"


def _as_markdown(note: Note) -> str:
    parts = []
    for part in note.parts:
        text = f"*{part.text}*" if part.italic else part.text
        parts.append(f"[{text}](<{part.url}>)" if part.url else text)
    return "".join(parts)


def finished_text(text: str, notes: SourceNotes, label: Label | None) -> str:
    number_in_order(text, notes)
    if not notes.used and label is None:
        return text
    parts = ["\n".join(label.lines)] if label else []
    parts.append(numbered(text, notes).strip())
    if notes.used:
        parts.append(f"{NOTES_HEADING}\n\n{listed(notes)}")
    return "\n\n".join(parts) + "\n"


def listed(notes: SourceNotes) -> str:
    return "\n".join(f"[{note.number}] {note.text_with_address}" for note in notes.used)


def cleaned_table(text: str, notes: SourceNotes, delimiter: str) -> tuple[str, str]:
    """The table with nothing but data, and a text that says which cell each note is about.

    A number with a marker beside it would no longer be a number to the program that reads it.
    """
    if not MARKER.search(text):
        return text, ""
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    head = rows[0] if rows else []
    places: dict[int, list[str]] = {}
    for line, row in enumerate(rows, start=1):
        for column, cell in enumerate(row):
            for match in MARKER.finditer(cell):
                name = _clean(head[column]) if column < len(head) and line > 1 else ""
                where = f"line {line}, {name}" if name else f"line {line}, column {column + 1}"
                places.setdefault(notes.number(int(match[1])), []).append(where)
            row[column] = _clean(cell)
    written = io.StringIO()
    csv.writer(written, delimiter=delimiter, lineterminator="\n").writerows(rows)
    entries = [
        f"[{note.number}] {'; '.join(places[note.number])}\n    {note.text_with_address}"
        for note in notes.used
    ]
    return written.getvalue(), "\n".join(entries)


def _clean(cell: str) -> str:
    return re.sub(r"\s*" + MARKER.pattern, "", cell).strip()
