"""The first reading of a request: a short question is answered directly, the rest is a job."""

import re

from ...reply import Reply
from ...request import ModelRequest
from ...scripting import answer
from . import story

_REQUEST = re.compile(r"<request>\n?(.*?)\n?</request>", re.DOTALL)
_WORK_WORDS = re.compile(
    r"\b(report|paper|brief\w*|memo|write|draft|workbook|spreadsheet|excel|email|compare|analy\w+"
    r"|slides|plan)\b",
    re.IGNORECASE,
)
_LONGEST_QUESTION = 160


def read_request(request: ModelRequest) -> Reply:
    asked = _asked(request.last_user)
    is_question = len(asked) <= _LONGEST_QUESTION and asked.rstrip().endswith("?")
    title = story.TITLE if story.is_rehearsed(asked) else story.OTHER_TITLE
    if is_question and not _WORK_WORDS.search(asked):
        return answer(request, mode="direct", title=title, deliverables=[], questions=[])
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
        clauses=_clauses(asked),
        limits=[],
        questions=[
            {
                "text": story.RECEIVER_QUESTION,
                "why": "The email is prepared for that address and for nobody else.",
                "options": ["The committee clerk", story.NO_RECEIVER],
                "blocking": False,
                "assumption": story.RECEIVER_ASSUMED,
            }
        ],
    )


def _asked(prompt: str) -> str:
    found = _REQUEST.search(prompt)
    return (found[1] if found else prompt).strip()


def _clauses(asked: str) -> list[dict[str, str]]:
    """A line is the person's own only when they asked for this job in the first place."""
    said = asked.casefold() if story.is_rehearsed(asked) else ""
    return [
        {
            "text": clause.text,
            "origin": "stated" if any(word in said for word in clause.stated_by) else "assumed",
            "how_checked": clause.how_checked,
        }
        for clause in story.CLAUSES
    ]
