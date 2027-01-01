"""A model that does what a test says, behind the mock gateway's real wire."""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from mock_gateway.errors import GatewayError
from mock_gateway.reply import Reply
from mock_gateway.request import ModelRequest
from mock_gateway.scripting import answer, call, use

from dobby.prompts.schemas import RESULT_QUESTIONS

type Behaviour = Callable[[ModelRequest], Reply]

_CONTENT = re.compile(r"<content>\n(.*)\n</content>", re.DOTALL)


def is_closing(request: ModelRequest) -> bool:
    """The work has ended, and what there is gets written down."""
    return "The work on this job ends now" in request.system


def submits(request: ModelRequest) -> Reply:
    return use(request, "submit")


def writes(request: ModelRequest, text: str, filename: str = "answer.md") -> Reply:
    return use(request, "write_deliverable", filename=filename, text=text)


def some_words(prompt: str) -> str:
    found = _CONTENT.search(prompt)
    lines = [line.strip() for line in (found[1] if found else prompt).splitlines() if line.strip()]
    return max(lines, key=len, default="")


def is_met(request: ModelRequest) -> Reply:
    """A reviewer that points to words which are really there."""
    return answer(request, verdict="met", seen="It is there.", quote=some_words(request.last_user))


def has_nothing_to_add(request: ModelRequest) -> Reply:
    """About work that has ended, so code says what is open."""
    return answer(request, asks=[], corrections=[], looks=[], holds="", rests_on="")


def holds_throughout(request: ModelRequest) -> Reply:
    questions = [{"question": n, "verdict": "holds"} for n in RESULT_QUESTIONS]
    return answer(request, answers=questions)


def in_text(tool: str, **arguments: Any) -> Reply:
    """A tool call written out, as a model without tool calling makes it."""
    call = json.dumps({"name": tool, "arguments": arguments})
    return Reply(text=f"<tool_call>\n{call}\n</tool_call>")


def said_in_text(request: ModelRequest, tool: str) -> bool:
    """Whether a result of this tool has come back to a model without tool calling."""
    return any(f'<tool_result name="{tool}">' in each.text for each in request.messages)


def writes_then_submits_in_text(request: ModelRequest) -> Reply:
    if said_in_text(request, "write_deliverable"):
        return in_text("submit")
    return in_text(
        "write_deliverable", filename="answer.md", text="Velmora runs 104 electric buses."
    )


@dataclass
class Script:
    """What the model answers. A test sets the parts it cares about.

    `work` sees the conversation of the lead and has no state of its own: a call that is sent
    again after a crash gets the same answer.
    """

    triage: dict[str, Any] = field(
        default_factory=lambda: {"mode": "direct", "title": "A question"}
    )
    work: Behaviour = submits
    assistant: Behaviour = submits
    in_text: Behaviour = writes_then_submits_in_text  # the lead of a model without tool calling
    review: Behaviour = is_met
    rules: Behaviour = answer  # the list of rules in a file that has to be followed
    amend: Behaviour = answer  # what is read out of an instruction; nothing, unless a test says so
    digest: Behaviour = has_nothing_to_add
    result: Behaviour = holds_throughout  # of a page, held against its material
    seen: list[ModelRequest] = field(default_factory=list)
    error: Exception | None = None  # a mistake in the test, which `Engine.until` raises

    def respond(self, request: ModelRequest) -> Reply:
        self.seen.append(request)
        try:
            return self._respond(request)
        except GatewayError:
            raise  # meant to happen
        except Exception as error:
            self.error = error
            raise GatewayError(400, f"The script broke: {error!r}") from error

    def _respond(self, request: ModelRequest) -> Reply:
        if request.wants("mode", "deliverables"):
            fields: dict[str, Any] = {"deliverables": []} | self.triage
            return answer(request, **fields)
        if request.wants("verdict", "quote"):
            return self.review(request)
        if request.wants("lines", "substantial"):
            return self.amend(request)
        if request.wants("asks", "corrections"):
            return self.digest(request)
        if request.wants("answers"):
            return self.result(request)
        if request.wants("rules"):
            return self.rules(request)
        if request.wanted_schema:
            return answer(request)
        if "one assignment" in request.system:
            return self.assistant(request)
        if request.tools:
            return self.work(request)
        if "<tools>" in request.system:
            return self.in_text(request)
        return Reply(text="What was found: 104 buses [source 1].")

    @property
    def work_requests(self) -> list[ModelRequest]:
        return [each for each in self.seen if each.offers("submit")]


__all__ = [
    "Reply",
    "Script",
    "answer",
    "call",
    "in_text",
    "is_met",
    "said_in_text",
    "submits",
    "use",
    "writes",
]
