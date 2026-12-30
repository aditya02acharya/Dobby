"""One behaviour for every demonstration model: it answers whatever part it is asked to play.

The part is recognised by the shape of the answer that is wanted and by the tools on offer, never
by the wording of a prompt.
"""

from ...reply import Reply
from ...request import ModelRequest
from ...scripting import answer
from ..plain import plain
from . import review, story
from .triage import read_request
from .work import lead

_OF_A_JOB = ("submit", "write_deliverable")  # tools that only a job of Dobby's offers


def play(request: ModelRequest) -> Reply:
    if request.wants("mode", "deliverables"):
        return read_request(request)
    if request.wants("verdict", "quote"):
        return review.judge_requirement(request)
    if request.wants("verdict", "narrower"):
        return review.judge_support(request)
    if request.wants("challenges") or request.wants("problems") or request.wants("lessons"):
        return review.find_nothing(request)
    if request.wants("remaining", "next_step"):
        return answer(
            request,
            established=[],
            finished=[],
            tried=[],
            remaining=["Everything the conversation does not show as done."],
            next_step="Look at the sources and files that exist, then go on from there.",
        )
    if request.wanted_schema is not None or request.output:
        return answer(request)
    if request.offers(*_OF_A_JOB) and request.free_to_call:
        return lead(request)
    if request.tools:
        return plain(request)  # somebody tries the model out, as Dobby's own test of a model does
    return Reply(text=story.SCRIPTED)
