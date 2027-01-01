"""The reviewers of the demonstration. They judge by what is in front of them.

A requirement counts as met only when a sentence of the deliverable shows it, and that sentence is
quoted, so the engine can look it up. What the script does not know it does not pretend to judge:
the check then cannot be made, and the job says so.
"""

import re
from dataclasses import replace

from ...reply import Reply
from ...request import ModelRequest
from ...scripting import answer
from . import story
from .story import Clause

_CONTENT = re.compile(r"<content>\n?(.*)\n?</content>", re.DOTALL)
_SENTENCE = re.compile(r"[^.!?\n]*[^.!?\n\s][.!?]+(?:\[\^c\d+\])*")
_MARKER = re.compile(r"\[\^c\d+\]")
_THE_REQUEST = re.compile(r"\bRequest:\s*(.+?)(?=\n[A-Z][^\n:]{3,60}:|\Z)", re.DOTALL)
_ADDED_LATER = re.compile(r"\binstruction\b[^\n:]*:[^\n]*\w", re.IGNORECASE)
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_ONLY_REHEARSED = (
    "The reviewer of this demonstration is a script. It knows the requirements of the rehearsed "
    "job about electric buses in Velmora and cannot judge any other."
)
_NOT_FOLLOWED = (
    "You gave an instruction after the request. The demonstration is a script and cannot follow it."
)


def judge_requirement(request: ModelRequest) -> Reply:
    asked, content = _question(request)
    wanted = _plain(asked)
    if "outside fact" in wanted:
        return _look_for_uncited_facts(request, content)
    if "conclusion" in wanted:
        return _conclusions_follow(request, content)
    clause = next((each for each in story.CLAUSES if _plain(each.text) in wanted), None)
    if clause is story.EVERY_FIGURE_CITED:
        return _every_figure_cited(request, content)
    if clause is not None:
        return _shown(request, clause, content)
    if "request" in wanted:
        return _whole_request(request, asked, content)
    return _judged(request, "cannot_tell", _ONLY_REHEARSED, missing=_ONLY_REHEARSED)


def judge_support(request: ModelRequest) -> Reply:
    """Supported when the passages hold every number of the claim. The script reads no more."""
    prompt = _first_question(request)
    claim = _between(prompt, "claim")
    shown = prompt.replace(claim, "") if claim else ""
    absent = [n for n in dict.fromkeys(_NUMBER.findall(claim)) if n not in _NUMBER.findall(shown)]
    if claim and _between(prompt, "passage") and not absent:
        return answer(request, missing="", verdict="supported", narrower="")
    lacking = f"The passage does not give {', '.join(absent)}." if absent else "No passage."
    return answer(request, missing=lacking, verdict="insufficient", narrower="")


def find_nothing(request: ModelRequest) -> Reply:
    """The sceptic and the critical reader of the demonstration raise no objection.

    The disagreement between the sources is recorded by the lead, and code checks that the
    briefing shows it.
    """
    return answer(request, challenges=[], problems=[], lessons=[])


def _shown(request: ModelRequest, clause: Clause, content: str) -> Reply:
    lines = [*_sentences(content), *content.splitlines()]
    where = next((line for line in lines if all(word in line for word in clause.shown_by)), "")
    if where:
        return _judged(request, "met", clause.seen, quote=where.strip())
    return _judged(request, "not_met", f"Not found: {clause.missing}", missing=clause.missing)


def _whole_request(request: ModelRequest, asked: str, content: str) -> Reply:
    """Only a request about the rehearsed subject can have been answered by the rehearsed job."""
    found = _THE_REQUEST.search(asked)
    if found is None:
        return _judged(request, "cannot_tell", _ONLY_REHEARSED, missing=_ONLY_REHEARSED)
    if not story.is_rehearsed(found[1]):
        other = (
            "The demonstration always does its one rehearsed job, about electric buses in "
            "Velmora. This request asks for something else."
        )
        return _judged(
            request, "not_met", other, missing="Connect a real model under Setup, and ask again."
        )
    if _ADDED_LATER.search(asked, found.end()):
        return _judged(request, "cannot_tell", _NOT_FOLLOWED, missing=_NOT_FOLLOWED)
    counted = story.CLAUSES[0]
    said = "It says how many buses carry passengers, which the request is about."
    return _shown(request, replace(counted, seen=said), content)


def _conclusions_follow(request: ModelRequest, content: str) -> Reply:
    """Each conclusion is a block: its own line, then the working and what it rests on."""
    blocks = [block.strip().splitlines() for block in content.split("\n\n") if block.strip()]
    for conclusion, *basis in blocks:
        said = conclusion.partition(":")[2].strip() or conclusion
        given = _NUMBER.findall("\n".join(basis))
        if absent := [n for n in _NUMBER.findall(said) if n not in given]:
            seen = f"{', '.join(absent)} is in none of the lines it rests on."
            return _judged(request, "not_met", seen, quote=said, missing="Working that shows it.")
    boldest = blocks[0][0].partition(":")[2].strip() if blocks else ""
    seen = "Every figure of each conclusion is in its working or in what it rests on."
    return _judged(request, "met", seen, quote=boldest)


def _every_figure_cited(request: ModelRequest, content: str) -> Reply:
    with_figures = [each for each in _sentences(content) if _NUMBER.search(_MARKER.sub("", each))]
    bare = [each for each in with_figures if not _MARKER.search(each)]
    missing = story.EVERY_FIGURE_CITED.missing
    if bare:
        seen = f"{len(bare)} of {len(with_figures)} sentences with a figure carry no citation."
        return _judged(request, "not_met", seen, quote=bare[0], missing=missing)
    if not with_figures:
        return _judged(request, "not_met", "No sentence states a figure.", missing=missing)
    seen = f"All {len(with_figures)} sentences with a figure carry a citation marker."
    return _judged(request, "met", seen, quote=with_figures[0])


def _look_for_uncited_facts(request: ModelRequest, content: str) -> Reply:
    """Asked the other way round: the requirement is that no listed sentence states a fact."""
    listed = [line.lstrip("- ").strip() for line in content.splitlines() if line.strip()]
    facts = [line for line in listed if _NUMBER.search(line)]
    if facts:
        seen = "This sentence states a figure and names no source for it."
        return _judged(request, "not_met", seen, quote=facts[0], missing="A source for it.")
    seen = "None of these sentences states a figure or a date that would need a source."
    return _judged(request, "met", seen, quote=listed[0] if listed else "")


def _judged(
    request: ModelRequest, verdict: str, seen: str, *, quote: str = "", missing: str = ""
) -> Reply:
    return answer(
        request,
        seen=seen,
        quote=quote,
        picture=0,
        part="",
        other_reading="",
        verdict=verdict,
        missing=missing,
    )


def _question(request: ModelRequest) -> tuple[str, str]:
    """What is asked, and the content it is asked about."""
    prompt = _first_question(request)
    found = _CONTENT.search(prompt)
    if found is None:
        return prompt, prompt
    return prompt.replace(found[0], ""), found[1]


def _first_question(request: ModelRequest) -> str:
    """The material. A later message only says that a quote was not found."""
    return next((m.text for m in request.messages if m.role == "user"), "")


def _plain(text: str) -> str:
    return " ".join(text.casefold().split())


def _between(prompt: str, tag: str) -> str:
    found = re.search(rf"<{tag}>\n?(.*?)\n?</{tag}>", prompt, re.DOTALL)
    return found[1].strip() if found else ""


def _sentences(content: str) -> list[str]:
    return [found.group().strip() for found in _SENTENCE.finditer(content)]
