"""A model that turns the files of a person into slides, in the look of another file of theirs.

Ask for “eight slides”, and hand over a text file with the facts and a presentation or template to
look like. It copies one sentence of the text to each slide, so the slides are dull and the look is
all there is to see.
"""

import re
from itertools import cycle
from string import ascii_uppercase

from ..model import Model
from ..reply import Reply
from ..request import ModelRequest, ToolResult
from ..scripting import answer, use
from ..settings import Settings
from . import documents

FILENAME = "slides.md"
_ITEM = re.compile(r"(?m)^([A-Z]{1,2}) (.+?), (facts|look)\b")
_REQUEST = re.compile(r"<request>\n?(.*?)\n?</request>", re.DOTALL)
_OUTSIDE = re.compile(r'<outside from="[^"]*">\n(.*?)\n</outside>', re.DOTALL)
_SOURCE = re.compile(r"\[source (\d+)\]")
_MARKER = re.compile(r"\[\^c\d+\]")
_NUMBERS = ("three", "four", "five", "six", "seven", "eight", "nine", "ten")
_WANTED = re.compile(rf"\b(\d+|{'|'.join(_NUMBERS)}) slides\b", re.IGNORECASE)
_USUAL = 5


def respond(request: ModelRequest) -> Reply:
    if request.wants("mode", "deliverables"):
        return _read_request(request)
    if request.wanted_schema is None and not request.output and request.free_to_call:
        return _work(request)
    return documents.respond(request)


def _read_request(request: ModelRequest) -> Reply:
    found = _REQUEST.search(request.last_user)
    words = found[1].strip() if found else ""
    files = _ITEM.findall(request.last_user)
    look = next((letter for letter, _, use_ in files if use_ == "look"), "")
    return answer(
        request,
        mode="substantial",
        title="Slides from the files",
        purpose="Show what is in the files.",
        audience="Whoever asked.",
        success="The slides have the look that was given.",
        deliverables=[
            {
                "kind": "slides",
                "title": "Slides",
                "look": look,
                "covers": [letter for letter, _, use_ in files if use_ == "facts"],
            }
        ],
        clauses=[{"text": words, "words": words, "how_checked": "Look at the slides."}],
        limits=[],
        uses=[],
        open_points=[],
    )


def _work(request: ModelRequest) -> Reply:
    """Read the files, cite a sentence for each slide after the first, write, and hand in."""
    letters = [letter for letter, _, use_ in _ITEM.findall(request.last_user) if use_ == "facts"]
    opened = {each.arguments.get("name"): each for each in request.results("read_file")}
    for letter in letters:
        if letter not in opened:
            return use(request, "read_file", name=letter)
    sentences = [
        (source, sentence) for letter in letters for source, sentence in _sentences(opened[letter])
    ][: _wanted(request) - 1]
    cited = {each.arguments.get("statement"): each.text for each in request.results("cite")}
    for source, sentence in sentences:
        if sentence not in cited:
            quotes = [{"source": source, "quote": sentence}]
            return use(request, "cite", statement=sentence, kind="finding", quotes=quotes)
    if not request.results("write_deliverable"):
        slides = ["# What the files say"]
        # Letters, because a number in a title would be a figure without a source.
        for letter, (_, sentence) in zip(cycle(ascii_uppercase), sentences, strict=False):
            marker = _MARKER.search(cited[sentence])
            slides.append(f"# Point {letter}\n\n- {sentence}{marker[0] if marker else ''}")
        text = "\n\n---\n\n".join(slides)
        return use(request, "write_deliverable", filename=FILENAME, text=text, kind="slides")
    return use(request, "submit", headline=f"{len(sentences) + 1} slides are ready.")


def _wanted(request: ModelRequest) -> int:
    told = "\n".join(each.text for each in request.messages if each.role == "user")
    if found := _WANTED.search(told):
        word = found[1].lower()
        return _NUMBERS.index(word) + 3 if word in _NUMBERS else max(2, int(word))
    return _USUAL


def _sentences(opened: ToolResult) -> list[tuple[int, str]]:
    source = _SOURCE.search(opened.text)
    if source is None:
        return []
    text = "\n".join(_OUTSIDE.findall(opened.text))
    parts = [each.strip() for each in re.split(r"(?<=[.!?])\s+|\n+", text)]
    return [(int(source[1]), each) for each in parts if len(each.split()) > 3]


def models(_: Settings) -> list[Model]:
    return [
        Model(
            id="mock/deck",
            name="Mock: Slides",
            description="Puts the sentences of a file on slides, in the look of another file.",
            respond=respond,
        )
    ]
