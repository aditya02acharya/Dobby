"""What is measured for each prompt: its cases, the question they become, and who grades.

To add a suite: write `cases/<name>.toml` and a grader, and add an entry to `SUITES`.
"""

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import Any

from pydantic import BaseModel

from dobby.checks.kinds.interactive import asked
from dobby.core.errors import DobbyError
from dobby.engine.kit import MAX_REPAIRS
from dobby.prompts import schemas
from dobby.prompts.files import PromptFile, shipped
from dobby.prompts.registry import render

from . import next_tool
from .answers import ChosenForm, CorrectedText, NextStep, SetOut, WorkedOut
from .cases import Case, Split, load
from .drawing import data_url
from .graders import (
    amend,
    choices,
    digest,
    figures,
    forms,
    memory,
    pages,
    questions,
    reviews,
    rules,
    steps,
    texts,
    triage,
)
from .grading import Grade


class NotMeasured(DobbyError):
    code = "not_measured"


@dataclass(frozen=True)
class Question:
    system: str
    user: str
    pictures: tuple[str, ...] = ()  # as data addresses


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
    pictures = tuple(data_url(each) for each in case.input.get("pictures", []))
    return Question(rendered.text, rendered.user, pictures)


def _placing(prompt: PromptFile, case: Case) -> Question:
    """One objection, and all that the reviewer who made it was shown."""
    asked = _directly(shipped()["deliverable_review"], case)
    values = {"problem": case.text("problem"), "where": case.text("where"), "shown": asked.user}
    rendered = render(prompt, values)
    return Question(rendered.text, rendered.user, asked.pictures)


def _leaving(prompt: PromptFile, case: Case) -> Question:
    """The agent is asked at the end of the view it has, with its own instructions."""
    asked = render(prompt, {"words": case.text("words")}).text
    return Question(shipped()["lead"].system, f"{case.text('messages')}\n\n{asked}")


def _next_tool(name: str, prompt: PromptFile, case: Case) -> Question:
    return Question(*next_tool.ask(shipped() | {name: prompt}, case, name))


def _solving(prompt: PromptFile, case: Case) -> Question:
    values = {name: case.text(name) for name in ("audience", "page", "passages")}
    rendered = render(prompt, values | {"questions": asked(questions.question(case))})
    return Question(rendered.text, rendered.user)


def _looking(prompt: PromptFile, case: Case) -> Question:
    asked = _directly(prompt, case)
    return Question(asked.system, asked.user, (data_url(case.input["picture"]),))


def _recomputing(prompt: PromptFile, case: Case) -> Question:
    """Nobody runs what a model wrote on this machine, so it says what its program would print."""
    asked = _directly(prompt, case)
    return Question(
        asked.system,
        f"{asked.user}\n\nHere nobody runs a program. Work the figures out by hand, step by step "
        "as yours would, and answer with the values that it would print.",
    )


def _page(prompt: PromptFile, case: Case) -> Question:
    """The guide as the lead gets it, except that the page is the whole answer."""
    parts = [
        f"<request>\n{case.text('request')}\n</request>",
        f"Brief:\n{case.text('brief')}",
        case.text("sources"),
        "Here you have no tools and no libraries. Answer with the whole HTML file only.",
    ]
    return Question(
        f"{shipped()['lead'].system}\n\n{render(prompt, {}).text}",
        "\n\n".join(filter(None, parts)),
    )


def _choosing(prompt: PromptFile, case: Case) -> Question:
    """The lead with this prompt, asked what it would make and what that says when it is used. Of
    two wordings it gets the one for a model that makes no pages."""
    asked = (
        "Here you have no tools. Say which form the finished result gets, what they read first, "
        "and what in it is empty until the person gives it."
    )
    if later := case.text("later"):
        asked += f"\n\nIt is used at these moments. Say what it tells them at each:\n{later}"
    values = {"guide": "", "no_pages": "yes"}
    form = render(prompt, {name: values[name] for name in prompt.inputs})
    return _with_form(form.text, case, asked)


def _making(name: str, prompt: PromptFile, case: Case) -> Question:
    """The lead once it has opened this guide. `name` is what the guide is called there."""
    asked = "Here nothing runs. Answer with the whole Python program only, in one block."
    return _with_form(f"{shipped()['form'].system}\n\n{name}:\n{prompt.system}", case, asked)


def _with_form(form: str, case: Case, asked: str) -> Question:
    parts = [f"<request>\n{case.text('request')}\n</request>", case.text("material"), asked]
    return Question(f"{shipped()['lead'].system}\n\n{form}", "\n\n".join(filter(None, parts)))


def _weighing(prompt: PromptFile, case: Case) -> Question:
    """The lead with a request, what it has recorded, and this tool, to use or not."""
    parts = [
        f"<request>\n{case.text('request')}\n</request>",
        f"Recorded claims:\n{case.text('claims')}",
        f"The tool weigh_options:\n{prompt.system}",
        "Do you use it now, and with what? Nothing else is on offer.",
    ]
    return Question(shipped()["lead"].system, "\n\n".join(parts))


def _repair(prompt: PromptFile, case: Case) -> Question:
    """The repair notice as the agent gets it, except that it answers with the corrected text."""
    values = {"attempt": "1", "attempts": str(MAX_REPAIRS)}
    values |= {name: case.text(name) for name in prompt.inputs if name not in values}
    notice = render(prompt, values).text
    material = (
        f"Sources you have read:\n{case.text('sources')}\n\n<text>\n{case.text('text')}\n</text>"
    )
    return Question(
        shipped()["lead"].system,
        f"{material}\n\n{notice}\n\nHere you have no tools. Answer with the whole corrected text. "
        "Where you would call cite again, write [^new] for the marker that it would return.",
    )


def _closing(prompt: PromptFile, case: Case) -> Question:
    """What the lead is shown at the end, except that it answers with the text of the file."""
    parts = [
        f"<request>\n{case.text('request')}\n</request>",
        case.text("shown"),
        f"The brief:\n{case.text('brief')}",
        f"The promised file: {case.text('file')}",
    ]
    if locked := case.text("locked"):
        parts.append(f"A person wrote this, and it stays: {locked}")
    parts.append("Here you have no tools. Answer with the whole text of the promised file.")
    return Question(render(prompt, {}).text, "\n\n".join(parts))


type _Entry = tuple[
    str,
    type[BaseModel] | None,
    Callable[[PromptFile, Case], Question],
    Callable[[Case, Any], Grade],
]

SUITES: dict[str, _Entry] = {
    "triage": ("triage", schemas.Triage, _directly, triage.grade),
    "amend": ("amend", schemas.Amendment, _directly, amend.grade),
    "support_review": (
        "support_review",
        schemas.SupportJudgement,
        _directly,
        reviews.grade_support,
    ),
    "sceptic": ("sceptic", schemas.Challenges, _directly, reviews.grade_challenges),
    "clause_review": ("clause_review", schemas.ClauseJudgement, _directly, reviews.grade_clause),
    "deliverable_review": ("deliverable_review", schemas.Review, _directly, reviews.grade_review),
    "result_review": ("result_review", schemas.ResultReview, _directly, reviews.grade_result),
    "digest": ("digest", schemas.DigestAnswer, _directly, digest.grade),
    "place_again": ("place_again", schemas.Placed, _placing, reviews.grade_placed),
    "repair": ("repair", CorrectedText, _repair, steps.grade_correction),
    "closing": ("closing", CorrectedText, _closing, steps.grade_correction),
    "findings": ("findings", None, _leaving, memory.grade_findings),
    "rules_from_file": (
        "rules_from_file",
        schemas.FoundRules,
        _directly,
        rules.grade_found,
    ),
    "rules_review": ("rules_review", schemas.RulesReview, _directly, rules.grade_review),
    "solve_questions": (
        "solve_questions",
        schemas.SolvedQuestions,
        _solving,
        questions.grade_solved,
    ),
    "look": ("look", None, _looking, texts.grade_text),
    "work_sample": ("work_sample", None, _directly, texts.grade_text),
    "recompute": ("recompute", WorkedOut, _recomputing, figures.grade_figures),
    "interactive_page": ("interactive_page", None, _page, pages.grade_page),
    "form": ("form", ChosenForm, _choosing, forms.grade_form),
    "form.words": ("form_words", ChosenForm, _choosing, forms.grade_form),
    "page_reference": (
        "page_reference",
        None,
        partial(_making, "guides/pages.md"),
        forms.grade_program,
    ),
    "drawing": ("drawing", None, partial(_making, "guides/drawing.md"), forms.grade_program),
    "interactions": ("interactions", schemas.Interactions, _directly, pages.grade_plan),
    "tool.weigh_options": ("choices", SetOut, _weighing, choices.grade),
    "learn": ("learn", schemas.Suggestions, _directly, memory.grade_suggestions),
}
