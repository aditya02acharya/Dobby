"""Letting somebody else answer: questions as JSONL out, answers as JSONL in."""

import json
from collections.abc import Iterable, Sequence
from hashlib import sha256
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from dobby.core.errors import Invalid
from dobby.gateway.json_schema import find_json
from dobby.prompts.files import PromptFile

from .cases import Case
from .grading import Grade
from .runner import Result
from .suites import Suite


def public_id(suite: Suite, case: Case) -> str:
    """The case's own id often gives the answer away, such as "repair-tempting-delete"."""
    return f"q-{sha256(f'{suite.prompt}/{case.id}'.encode()).hexdigest()[:10]}"


def export(suite: Suite, prompt: PromptFile, cases: Sequence[Case]) -> Iterable[str]:
    """One line for each case. It holds all that the model would see, and not what is expected.

    The order is mixed, because cases about one subject answer each other when read in a row.
    """
    schema = suite.schema.model_json_schema() if suite.schema else None
    for case in sorted(cases, key=lambda case: public_id(suite, case)):
        question = suite.ask(prompt, case)
        line = {
            "id": public_id(suite, case),
            "system": question.system,
            "user": question.user,
            **({"pictures": question.pictures} if question.pictures else {}),
            "answer": "plain text" if schema is None else {"json_schema": schema},
        }
        yield json.dumps(line, ensure_ascii=False)


def grade(suite: Suite, path: Path) -> list[Result]:
    """Lines of `{"id": …, "answer": …}`, where the answer is an object or text with JSON in it."""
    cases = {public_id(suite, case): case for case in suite.cases}
    results: dict[str, Result] = {}
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as problem:
        raise Invalid(f"{path} cannot be read: {problem}") from problem
    # Not `splitlines`, which also splits at separators that are allowed inside JSON text.
    for number, line in enumerate(text.split("\n"), start=1):
        if not line.strip():
            continue
        try:
            data = json.loads(line)
            case, answer = cases[data["id"]], data["answer"]
        except (ValueError, KeyError, TypeError) as problem:
            raise Invalid(f"Line {number} is not an answer to {suite.prompt}: {problem}") from None
        if "system" in data and "user" in data:
            raise Invalid(f"Line {number} is a question. {path} seems to be the exported file.")
        if case.id in results:
            raise Invalid(f"Line {number} answers {data['id']} a second time.")
        results[case.id] = _graded(suite, case, answer)
    if not results:
        raise Invalid(f"{path} holds no answers.")
    return list(results.values())


def _graded(suite: Suite, case: Case, answer: Any) -> Result:
    try:
        said = read_answer(suite.schema, answer)
    except ValueError as problem:
        feedback = f"There was no usable answer. {problem}"
        return Result.of(case, Grade(0.0, passed=False, feedback=feedback), answer)
    return Result.of(case, suite.grade(case, said), answer)


def read_answer(schema: type[BaseModel] | None, answer: Any) -> Any:
    if schema is None:
        if not isinstance(answer, str) or not answer.strip():
            raise ValueError("Plain text was expected.")
        return answer
    if isinstance(answer, str) and (found := find_json(answer)) is not None:
        answer = json.loads(found, strict=False)
    try:
        return schema.model_validate(answer)
    except ValidationError as error:
        first = error.errors()[0]
        place = ".".join(str(part) for part in first["loc"]) or "the answer"
        raise ValueError(f"{place}: {first['msg']}") from error
