"""A review model whose answers each test decides. It speaks through the real mock gateway."""

import re
from collections.abc import Callable, Collection
from typing import Any

from mock_gateway.model import Model
from mock_gateway.reply import Reply
from mock_gateway.request import ModelRequest
from mock_gateway.scripting import answer

from dobby.prompts.schemas import RESULT_QUESTIONS, DigestAnswer

REVIEWER = "checks/reviewer"
WORKER = "checks/worker"
SECOND = "checks/second"
# Said here, because the mock would make up a picture.
IN_WORDS: dict[str, Any] = {"picture": 0, "part": ""}


class ScriptedReviewer:
    """Honest unless told otherwise: it approves, and points to a line that is really there."""

    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []
        self.clause: Callable[[str, str], dict[str, Any]] = approve
        self.support: Callable[[str], dict[str, Any]] = lambda _: {"verdict": "supported"}
        self.problems: Callable[[str], list[dict[str, Any]]] = lambda _: []
        self.faults: Callable[[str], list[dict[str, Any]]] = lambda _: []  # of a page as a result
        self.questions: Collection[int] = RESULT_QUESTIONS  # that it answers of those
        self.placed: Callable[[str], dict[str, Any]] = holds
        self.rules: Callable[[str], list[dict[str, Any]]] = lambda _: []
        self.program = "print('{}')"
        self.steps: list[dict[str, Any]] = []
        self.solve: Callable[[str], list[dict[str, Any]]] = lambda _: []  # questions of a page
        self.digest: Callable[[str], dict[str, Any]] = nothing_to_say
        self.failure: Exception | None = None

    def respond(self, request: ModelRequest) -> Reply:
        self.requests.append(request)
        if self.failure:
            raise self.failure
        fields = _fields(request)
        text = "\n".join(message.text for message in request.messages if message.role == "user")
        if {"quote", "seen"} <= fields:
            said = self.clause(_between(f"{text}\n", "Requirement: ", "\n"), shown(text))
            fair: dict[str, Any] = IN_WORDS | {"other_reading": ""} | said
            return answer(request, **fair)
        if {"holds", "picture"} <= fields:
            return answer(request, **(IN_WORDS | self.placed(text)))
        if "corrections" in fields:
            whole = DigestAnswer.model_validate(self.digest(text))  # the mock fills gaps with words
            return answer(request, **whole.model_dump())
        if "problems" in fields:
            return answer(request, problems=[IN_WORDS | e for e in self.problems(shown(text))])
        if "answers" in fields:
            said = every_question(self.faults(text))
            return answer(request, answers=[e for e in said if e["question"] in self.questions])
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
            Model(SECOND, SECOND, "", self.respond, vision=True),
        ]


def approve(clause: str, content: str) -> dict[str, Any]:
    lines = [each for each in content.splitlines() if not each.startswith("=== ")]
    line = next((each for each in lines if len(each.split()) > 3), content)
    return {"seen": "It is there.", "quote": line.strip(), "verdict": "met", "missing": ""}


def reject(seen: str, quote: str = "") -> dict[str, Any]:
    return {"seen": seen, "quote": quote, "verdict": "not_met", "missing": "It has to be there."}


def every_question(faults: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The faults, and that all else holds."""
    empty = {"where": "", "material": "", "why": "", "weight": ""}
    found = [empty | {"verdict": "does_not_hold"} | each for each in faults]
    rest = set(RESULT_QUESTIONS) - {each["question"] for each in found}
    return [*found, *({"question": n, "verdict": "holds"} | empty for n in sorted(rest))]


def holds(_: str) -> dict[str, Any]:
    """And still names no place."""
    return {"seen": "", "holds": True, "where": ""}


def nothing_to_say(_: str) -> dict[str, Any]:
    """About ended work, so that code writes all of it."""
    return {"asks": [], "corrections": [], "looks": []}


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
