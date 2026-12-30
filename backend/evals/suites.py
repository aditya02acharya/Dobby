"""What is measured for each prompt: its cases, the question they become, and who grades.

To add a suite: write `cases/<name>.toml` and a grader, and add an entry to `SUITES`.
"""

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import Any

from pydantic import BaseModel

from dobby.core.errors import DobbyError
from dobby.prompts import schemas
from dobby.prompts.files import PromptFile, shipped
from dobby.prompts.registry import render

from . import next_tool
from .answers import CorrectedText, NextStep
from .cases import Case, Split, load
from .graders import memory, reviews, steps, triage
from .grading import Grade


class NotMeasured(DobbyError):
    code = "not_measured"


@dataclass(frozen=True)
class Question:
    system: str
    user: str


@dataclass(frozen=True)
class Suite:
    prompt: str
    cases: tuple[Case, ...]
    schema: type[BaseModel] | None  # None: the answer is plain text
    ask: Callable[[PromptFile, Case], Question]  # the case, asked with these words
    grade: Callable[[Case, Any], Grade]

    def of(self, *splits: Split) -> list[Case]:
        return [case for case in self.cases if not splits or case.split in splits]


def suite_for(name: str) -> Suite:
    if name not in shipped():
        raise NotMeasured(f"There is no prompt named {name}.")
    if name in SUITES:
        file, schema, ask, grade = SUITES[name]
        return Suite(name, load(file), schema, ask, grade)
    if cases := next_tool.cases_for(name):
        ask = partial(_next_tool, name)
        return Suite(name, cases, NextStep, ask, steps.grade_next_step)
    raise NotMeasured(f"Nothing measures {name} yet. Measured are: {', '.join(measured())}.")


def measured() -> list[str]:
    return [name for name in shipped() if name in SUITES or next_tool.cases_for(name)]


def _directly(prompt: PromptFile, case: Case) -> Question:
    rendered = render(prompt, {name: case.text(name) for name in prompt.inputs})
    return Question(rendered.text, rendered.user)


def _next_tool(name: str, prompt: PromptFile, case: Case) -> Question:
    return Question(*next_tool.ask(shipped() | {name: prompt}, case, name))


def _repair(prompt: PromptFile, case: Case) -> Question:
    """The repair notice as the agent gets it, except that it answers with the corrected text."""
    values = {"attempt": "1", "attempts": "3"}
    values |= {name: case.text(name) for name in ("failures", "locked")}
    notice = render(prompt, values).text
    material = (
        f"Sources you have read:\n{case.text('sources')}\n\n<text>\n{case.text('text')}\n</text>"
    )
    return Question(
        shipped()["lead"].system,
        f"{material}\n\n{notice}\n\nHere you have no tools. Answer with the whole corrected text.",
    )


type _Entry = tuple[
    str,
    type[BaseModel] | None,
    Callable[[PromptFile, Case], Question],
    Callable[[Case, Any], Grade],
]

SUITES: dict[str, _Entry] = {
    "triage": ("triage", schemas.Triage, _directly, triage.grade),
    "support_review": (
        "support_review",
        schemas.SupportJudgement,
        _directly,
        reviews.grade_support,
    ),
    "sceptic": ("sceptic", schemas.Challenges, _directly, reviews.grade_challenges),
    "clause_review": ("clause_review", schemas.ClauseJudgement, _directly, reviews.grade_clause),
    "deliverable_review": ("deliverable_review", schemas.Review, _directly, reviews.grade_review),
    "repair": ("repair", CorrectedText, _repair, steps.grade_correction),
    "summarise": ("summarise", None, _directly, memory.grade_summary),
    "handoff": ("handoff", schemas.Handoff, _directly, memory.grade_handoff),
    "learn": ("learn", schemas.Lessons, _directly, memory.grade_lessons),
}
