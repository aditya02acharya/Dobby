"""A model that takes people at their word: its letter says back whatever is in force.

It is there to try rounds. "Also …" becomes a new requirement and other words change the first line
of the brief, "Spend at most …" is a limit, and "Make it a report" turns a short answer into work.
The file always has one paragraph for the request and one for each instruction that still counts,
so that what was taken back, stopped or gone back to can be seen in it.
"""

import re

from ..model import Model
from ..reply import Reply
from ..request import ModelRequest
from ..scripting import answer, use
from ..settings import Settings

LETTER, ANSWER = "letter.md", "answer.md"
_SECONDS = 2.0  # for one step, so that a person can say something meanwhile
_REQUEST = re.compile(r"<request>\n?(.*?)\n?</request>", re.DOTALL)
_INSTRUCTION = re.compile(r"<instruction>\n?(.*?)\n?</instruction>", re.DOTALL)
_SAID = re.compile(r"^- i\d+, [^:\n]+:(?: New\.)? (.+)$")
_GIVEN = re.compile(r"^(?:New instruction\.|The person read the result and wants it revised\.)")
_TAKEN_BACK = "This instruction was taken back."
_WHO = re.compile(r"^[^:\n]+: (.+)$")
_PROMISED = re.compile(r"(?m)^- (\S+\.md) \(")
_CONTENT = re.compile(r"<content>\n?(.*?)\n?</content>", re.DOTALL)
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_NEW = re.compile(r"\b(?:also|too|add|as well)\b", re.IGNORECASE)
_LIMIT = re.compile(r"^(?:spend|use) at most\b", re.IGNORECASE)
_LARGER = re.compile(r"\b(?:report|letter|spreadsheet)\b", re.IGNORECASE)


def respond(request: ModelRequest) -> Reply:
    if request.wants("mode", "deliverables"):
        return _read_request(request)
    if request.wants("lines", "substantial"):
        return _read_instruction(request)
    if request.wants("verdict", "quote"):
        lines = _first(_CONTENT, request.told).splitlines()
        quote = max((line.strip() for line in lines), key=len, default="")
        return answer(request, verdict="met", seen="It is there.", quote=quote)
    if request.wanted_schema is not None or request.output:
        return answer(request)
    if request.free_to_call and request.offers("write_deliverable"):
        return _work(request).delivered(seconds=_SECONDS)
    return Reply(text="The letter says what was asked for.")


def _read_request(request: ModelRequest) -> Reply:
    asked = _first(_REQUEST, request.last_user)
    if asked.endswith("?"):
        return answer(request, mode="direct", title="An answer", deliverables=[])
    return answer(
        request,
        mode="substantial",
        title="Letter",
        deliverables=[{"kind": "document", "title": "Letter"}],
        clauses=[
            {"text": each, "words": each, "how_checked": "Read the letter."}
            for each in _sentences(asked)
        ],
        limits=[],
        open_points=[],
    )


def _read_instruction(request: ModelRequest) -> Reply:
    said = _sentences(_first(_INSTRUCTION, request.last_user))
    has_brief = "<brief>" in request.last_user
    grows = not has_brief and any(map(_LARGER.search, said))
    lines = [
        {
            "words": each,
            "line": 0 if grows or _NEW.search(each) else 1,
            "text": each,
            "how_checked": "Read the letter.",
        }
        for each in said
        if not _LIMIT.search(each)
    ]
    return answer(
        request,
        lines=lines if has_brief or grows else [],
        limits=[each for each in said if _LIMIT.search(each)],
        substantial=grows,
        deliverables=[{"kind": "document", "title": "Letter"}] if grows else [],
    )


def _work(request: ModelRequest) -> Reply:
    text = _letter(request)
    written = request.results("write_deliverable")
    if written and written[-1].arguments.get("text") == text:
        return use(request, "submit", headline="The letter says what was asked for")
    names = _PROMISED.findall(request.told)
    filename = LETTER if LETTER in names or not names else names[-1]
    return use(request, "write_deliverable", filename=filename, text=text)


def _letter(request: ModelRequest) -> str:
    paragraphs = ["# What was asked for", _first(_REQUEST, request.told)]
    paragraphs += [f"Since then: {each}" for each in _in_force(request.told)]
    return "\n\n".join(paragraphs) + "\n"


def _sentences(text: str) -> list[str]:
    return [each.strip() for each in _SENTENCE.split(" ".join(text.split())) if each.strip()]


def _in_force(told: str) -> list[str]:
    """What counted when the view began, and what was said or taken back after it."""
    found: dict[str, None] = {}
    lines = told.splitlines()
    for before, line in zip(["", *lines], lines, strict=False):
        if said := _SAID.match(line):
            found[said[1]] = None
        elif said := _WHO.match(line):
            if _GIVEN.match(before):
                found[said[1]] = None
            elif before.startswith(_TAKEN_BACK):
                found.pop(said[1], None)
    return list(found)


def _first(pattern: re.Pattern[str], text: str) -> str:
    found = pattern.search(text)
    return found[1].strip() if found else ""


def models(_: Settings) -> list[Model]:
    return [
        Model(
            id="mock/rounds",
            name="Mock: Rounds",
            description="Writes back whatever is in force, to try rounds and instructions.",
            respond=respond,
        )
    ]
