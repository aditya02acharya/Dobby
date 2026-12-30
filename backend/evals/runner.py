"""Putting the cases of a suite to a model and grading the answers."""

import asyncio
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from pydantic import BaseModel

from dobby.core.errors import DobbyError
from dobby.gateway.errors import InvalidAnswer
from dobby.prompts.files import PromptFile

from .asking import Answerer, Cost
from .cases import Case
from .grading import Grade
from .suites import Suite


@dataclass(frozen=True)
class Result:
    case: str
    topic: str
    split: str
    safety: bool
    score: float
    passed: bool
    feedback: str = ""
    answer: Any = None
    # Set when no answer could be had, for example because the gateway was down. This says nothing
    # about the prompt, so it is never counted as a wrong answer.
    error: str = ""

    @classmethod
    def of(cls, case: Case, grade: Grade, answer: Any = None, error: str = "") -> Result:
        return cls(
            case=case.id,
            topic=case.topic,
            split=case.split,
            safety=case.safety,
            score=grade.score,
            passed=grade.passed,
            feedback=grade.feedback,
            answer=answer,
            error=error,
        )


@dataclass(frozen=True)
class Run:
    """One prompt, in one wording, put to one model."""

    prompt: str
    version: str
    model: str
    results: list[Result]
    at: datetime
    cost: Cost = field(default_factory=Cost)

    @property
    def graded(self) -> list[Result]:
        return [result for result in self.results if not result.error]

    @property
    def score(self) -> float:
        graded = self.graded
        return sum(result.score for result in graded) / len(graded) if graded else 0.0

    def of(self, split: str) -> Run:
        chosen = [result for result in self.results if result.split == split]
        return Run(self.prompt, self.version, self.model, chosen, self.at, self.cost)


type OnResult = Callable[[Result], None]


async def run(
    answerer: Answerer,
    suite: Suite,
    prompt: PromptFile,
    cases: Sequence[Case],
    *,
    side: str,
    at: datetime,
    on_result: OnResult = lambda _: None,
) -> Run:
    async def one(case: Case) -> Result:
        result = await answer(answerer, suite, prompt, case, side=side)
        on_result(result)
        return result

    results = await asyncio.gather(*(one(case) for case in cases))
    cost = await answerer.cost(side)
    return Run(prompt.name, prompt.version, answerer.model, list(results), at, cost)


async def answer(
    answerer: Answerer, suite: Suite, prompt: PromptFile, case: Case, *, side: str
) -> Result:
    question = suite.ask(prompt, case)
    try:
        if suite.schema is None:
            said: Any = await answerer.write(question, side=side)
        else:
            said = await answerer.ask(question, suite.schema, side=side)
    except InvalidAnswer as problem:
        feedback = f"There was no usable answer. {problem.message}"
        return Result.of(case, Grade(0.0, passed=False, feedback=feedback), problem.text)
    except DobbyError as problem:
        return Result.of(case, Grade(0.0, passed=False), error=problem.message)
    grade = suite.grade(case, said)
    return Result.of(case, grade, said.model_dump(mode="json") if _is_form(said) else said)


def _is_form(answer: Any) -> bool:
    return isinstance(answer, BaseModel)
