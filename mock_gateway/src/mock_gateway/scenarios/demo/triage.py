"""The first reading of a request: a short question is answered directly, the rest is a job."""

import re

from ...reply import Reply
from ...request import ModelRequest
from ...scripting import answer
from . import story
from .story import Clause

_WORK_WORDS = re.compile(
    r"\b(report|paper|brief\w*|memo|write|draft|workbook|spreadsheet|excel|email|compare|analy\w+"
    r"|slides|plan)\b",
    re.IGNORECASE,
)
_LONGEST_QUESTION = 160


def read_request(request: ModelRequest) -> Reply:
    asked = story.asked_in(request.last_user)
    is_question = len(asked) <= _LONGEST_QUESTION and asked.rstrip().endswith("?")
    title = story.TITLE if story.is_rehearsed(asked) else story.OTHER_TITLE
    if is_question and not _WORK_WORDS.search(asked):
        return answer(request, mode="direct", title=title, deliverables=[], open_points=[])
    return answer(
        request,
        mode="substantial",
        title=title,
        purpose="Show how Dobby carries out and checks a job, without a real model.",
        audience="The transport committee of Velmora, an invented town.",
        success="The committee can see how many electric buses really run, why the published "
        "numbers differ, and what the programme is forecast to cost.",
        deliverables=[
            {"kind": "document", "title": "Bus briefing"},
            {"kind": "spreadsheet", "title": "Fleet workbook"},
        ],
        clauses=[
            {"text": clause.text, "words": words, "how_checked": clause.how_checked}
            for clause in story.CLAUSES
            if (words := _words_for(clause, asked))
        ],
        limits=[],
        open_points=[_RECEIVER, *_assumed(asked)],
    )


_RECEIVER = {
    "question": story.RECEIVER_QUESTION,
    "assumption": story.RECEIVER_ASSUMED,
    "why": "The email is prepared for that address and for nobody else.",
    "changes": "recipient",
    "options": ["The committee clerk", story.NO_RECEIVER],
}


def _assumed(asked: str) -> list[dict[str, object]]:
    """What the rehearsed job does although nobody asked for it."""
    return [
        {
            "question": f"Is this wanted: {clause.text}?",
            "assumption": clause.text,
            "why": "A committee would expect it.",
            "changes": "little",
            "options": [],
        }
        for clause in story.CLAUSES
        if not _words_for(clause, asked)
    ]


def _words_for(clause: Clause, asked: str) -> str:
    """The sentence of the request that says it. A line is the person's own only when they asked
    for this job in the first place."""
    if not story.is_rehearsed(asked):
        return ""
    sentences = re.split(r"(?<=[.?!])\s+", asked)
    return next(
        (each for each in sentences if any(word in each.casefold() for word in clause.stated_by)),
        "",
    )
