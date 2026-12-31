"""Reopens an exported file and confirms that nothing it must carry was lost.

A note that disappears between Markdown and Word is a statement without a source, and nobody would
notice. So a file is only handed out when its own contents show every note and every passage that a
person locked.
"""

import csv
import html
import re
from collections.abc import Sequence
from pathlib import PurePosixPath

from dobby.deliverables.charts import SETTING
from dobby.deliverables.formats import OFFICE
from dobby.deliverables.passages import COMMENT
from dobby.evidence.marks import MARKER, markers

from .deck_plan import SPEAKER_NOTES
from .markup import data_lines, parse
from .notes import Note
from .packages import read_package, read_xml
from .tree import (
    Block,
    ChartBlock,
    Code,
    Heading,
    ListBlock,
    Paragraph,
    Picture,
    Quote,
    Rule,
    Spans,
    Table,
)

_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_TAG = re.compile(r"<(style|script)\b.*?</\1\s*>|<[^>]*>", re.IGNORECASE | re.DOTALL)
_REFER = re.compile(r"\bNOTEREF _RefNote(\d+)")


def losses(
    data: bytes, fmt: str, notes: Sequence[Note], locked: Sequence[str] = (), written: str = ""
) -> list[str]:
    """What is missing, in words. Empty when the file is as it should be.

    `written` is the text that the file was made from.
    """
    text, referred = _reopened(data, fmt)
    shown = _bare(text)
    missing = [
        f"note {note.number}"
        for note in notes
        if note.number not in referred or _bare(note.text) not in shown
    ]
    data_of_charts = data_lines(written) if locked else set()
    for passage in locked:
        if passage.startswith(("```", "~~~")):
            continue  # it only says that a chart, a table or code begins
        if passage in data_of_charts:
            pieces = _data(passage)
        elif fmt in {"md", "markdown"}:
            pieces = MARKER.split(passage)[::2]  # as they are, with all their Markdown
        else:
            speaker = SPEAKER_NOTES.match(passage)
            pieces = _pieces(parse(passage[speaker.end() :] if speaker else passage))
        if any(_bare(piece) not in shown for piece in pieces):
            missing.append(f"the locked words “{passage[:80]}”")
    return missing


def lost_citations(data: bytes, fmt: str, written: str, notes: Sequence[Note]) -> list[str]:
    """Markers that got no number, unless the file shows them as they are, as part of code."""
    known = {note.claim_number for note in notes}
    absent = [n for n in markers(COMMENT.sub("", written)) if n not in known]
    if not absent:
        return []
    text, _ = _reopened(data, fmt)
    return [f"the citation [^c{number}]" for number in absent if f"[^c{number}]" not in text]


def _reopened(data: bytes, fmt: str) -> tuple[str, set[int]]:
    """The words of the file, and the numbers of the notes that its text refers to."""
    if f".{fmt}" in OFFICE:
        return _office(data)
    if fmt == "zip":
        texts = [
            content.decode("utf-8", "replace")
            for path, content in read_package(data).items()
            if PurePosixPath(path).suffix.lower() in {".txt", ".csv", ".tsv"}
        ]
        return "\n".join(texts), _in_brackets("\n".join(texts))
    text = data.decode("utf-8", "replace")
    if fmt in {"html", "htm"}:
        linked = {int(number) for number in re.findall(r'href="#note-(\d+)"', text)}
        return html.unescape(_TAG.sub("", text)), linked
    if fmt in {"md", "markdown"}:
        body = re.sub(r"^\[\^\d+\]:.*$", "", text, flags=re.MULTILINE)
        plain = re.sub(r"\[([^\]]*)\]\(<[^>]*>\)", lambda link: link[1], text)
        plain = _bare(re.sub(r"\[\^\d+\]", "", text)) + _bare(plain)
        return plain, {int(number) for number in re.findall(r"\[\^(\d+)\]", body)}
    return text, _in_brackets(text)


def _office(data: bytes) -> tuple[str, set[int]]:
    texts: list[str] = []
    referred: set[int] = set()
    for path, content in read_package(data).items():
        if not path.endswith(".xml") or path.startswith(("docProps/", "customXml/", "_rels/")):
            continue
        root = read_xml(content)
        texts += [
            "".join(node.text or "" for node in paragraph.iter("{*}t"))
            for paragraph in root.iter(f"{_W}p", f"{_A}p", "{*}si", "{*}is")
        ]
        texts += [node.text or "" for node in root.iter(f"{_C}v")]
        # What a chart does not write out, such as the heading of its first column.
        texts += [node.get("descr", "") for node in root.iter("{*}docPr", "{*}cNvPr")]
        referred |= {int(node.get(f"{_W}id")) for node in root.iter(f"{_W}endnoteReference")} | {
            int(number) for number in _REFER.findall(content.decode("utf-8", "replace"))
        }
        for run in root.iter(f"{_A}r"):  # small raised numbers on slides
            look = run.find(f"{_A}rPr")
            if look is not None and look.get("baseline"):
                referred |= set(map(int, re.findall(r"\d+", "".join(run.itertext()))))
    text = "\n".join(texts)
    return text, referred | _in_brackets(text)


def _in_brackets(text: str) -> set[int]:
    return {int(number) for number in re.findall(r"\[(\d+)\]", text)}


def _bare(text: str) -> str:
    """Without anything that a format may set differently: spaces, and marks of Markdown."""
    return re.sub(r"[\s*_\\|]+", "", text)


def _pieces(blocks: Sequence[Block]) -> list[str]:
    """Words that must stay together: between them, a file may have the number of a note."""
    found: list[str] = []
    for block in blocks:
        match block:
            case Heading() | Paragraph():
                found += _between_notes(block.spans)
            case Quote():
                found += _pieces(block.blocks)
            case ListBlock():
                for item in block.items:
                    found += _pieces(item)
            case Table():
                for row in block.rows:
                    for cell in row:
                        found += _between_notes(cell)
            case Code():
                found += block.text.splitlines()
            case ChartBlock() | Picture() | Rule():
                pass
    return found


def _data(line: str) -> list[str]:
    """The words of a line of a chart. Its numbers are drawn, and written in another way."""
    if setting := SETTING.fullmatch(line):
        return [] if setting[1].lower() == "type" else _pieces(parse(setting[2]))
    cells = next(csv.reader([MARKER.sub("", line)], skipinitialspace=True), [])
    return [cell for cell in cells if not re.search(r"\d", cell)]


def _between_notes(spans: Spans) -> list[str]:
    pieces = [""]
    for span in spans:
        if span.claim is not None or span.line_break:
            pieces.append("")
        else:
            pieces[-1] += span.text
    return pieces
