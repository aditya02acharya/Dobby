"""A review model whose answers each test decides. It speaks through the real mock gateway."""

import re
from collections.abc import Callable
from typing import Any

from mock_gateway.model import Model
from mock_gateway.reply import Reply
from mock_gateway.request import ModelRequest
from mock_gateway.scripting import answer

REVIEWER = "checks/reviewer"
WORKER = "checks/worker"


class ScriptedReviewer:
    """Honest unless told otherwise: it approves, and points to a line that is really there."""

    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []
        self.clause: Callable[[str, str], dict[str, Any]] = approve
        self.support: Callable[[str], dict[str, Any]] = lambda _: {"verdict": "supported"}
        self.problems: Callable[[str], list[dict[str, Any]]] = lambda _: []
        self.rules: Callable[[str], list[dict[str, Any]]] = lambda _: []
        self.program = "print('{}')"
        self.steps: list[dict[str, Any]] = []
        self.solve: Callable[[str], list[dict[str, Any]]] = lambda _: []  # questions of a page
        self.failure: Exception | None = None

    def respond(self, request: ModelRequest) -> Reply:
        self.requests.append(request)
        if self.failure:
            raise self.failure
        fields = _fields(request)
        text = "\n".join(message.text for message in request.messages if message.role == "user")
        if {"quote", "seen"} <= fields:
            return answer(
                request, **self.clause(_between(f"{text}\n", "Requirement: ", "\n"), shown(text))
            )
        if "problems" in fields:
            return answer(request, problems=self.problems(shown(text)))
        if "judgements" in fields:
            return answer(request, judgements=self.rules(shown(text)))
        if "program" in fields:
            return answer(request, approach="", program=self.program)
        if "steps" in fields:
            return answer(request, steps=self.steps)
        if "solved" in fields:
            return answer(request, solved=self.solve(text))
        if "verdict" in fields:
            return answer(request, **self.support(text))
        return answer(request)

    @property
    def shown(self) -> list[str]:
        return [
            "\n".join(message.text for message in request.messages) for request in self.requests
        ]

    def models(self) -> list[Model]:
        return [
            Model(REVIEWER, REVIEWER, "", self.respond, vision=True),
            Model(WORKER, WORKER, "", self.respond, vision=False),
        ]


def approve(clause: str, content: str) -> dict[str, Any]:
    lines = [each for each in content.splitlines() if not each.startswith("=== ")]
    line = next((each for each in lines if len(each.split()) > 3), content)
    return {"seen": "It is there.", "quote": line.strip(), "verdict": "met", "missing": ""}


def reject(seen: str, quote: str = "") -> dict[str, Any]:
    return {"seen": seen, "quote": quote, "verdict": "not_met", "missing": "It has to be there."}


def shown(text: str) -> str:
    return _between(text, "<content>\n", "\n</content>")


def _between(text: str, start: str, end: str) -> str:
    found = re.search(re.escape(start) + r"(.*?)" + re.escape(end), text, re.DOTALL)
    return found[1] if found else ""


def _fields(request: ModelRequest) -> set[str]:
    schema = request.wanted_schema
    if schema is None and request.tool_choice.name:
        tool = request.tool(request.tool_choice.name)
        schema = tool.parameters if tool else None
    return set((schema or {}).get("properties", {}))
