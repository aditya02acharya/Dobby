"""A model that does what a test says, behind the mock gateway's real wire."""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from mock_gateway.errors import GatewayError
from mock_gateway.reply import Reply
from mock_gateway.request import ModelRequest
from mock_gateway.scripting import answer, call, use

type Behaviour = Callable[[ModelRequest], Reply]

_CONTENT = re.compile(r"<content>\n(.*)\n</content>", re.DOTALL)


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
    review: Behaviour = is_met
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
        if request.wanted_schema:
            return answer(request)
        if "one assignment" in request.system:
            return self.assistant(request)
        if request.tools:
            return self.work(request)
        return Reply(text="What was found: 104 buses [source 1].")

    @property
    def work_requests(self) -> list[ModelRequest]:
        return [each for each in self.seen if each.offers("submit")]


__all__ = ["Reply", "Script", "answer", "call", "is_met", "submits", "use", "writes"]
