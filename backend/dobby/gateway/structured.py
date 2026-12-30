"""Answers in a given shape: what models are told, and checking what they send."""

import json
from dataclasses import dataclass, replace

from pydantic import BaseModel, ValidationError

from .json_schema import find_json, loose_schema, strict_schema
from .plan import Plan, Rung, Shape
from .types import Finish, ModelCall, ModelTurn

_MOST_PROBLEMS = 10

_INSTRUCTIONS = """\
# Form of the answer

Answer with one JSON object and nothing else: no words before or after it. It must fit this JSON \
schema:

{schema}"""

_REPAIR = """\
Your answer does not fit the form that was asked for:

{problems}

Send the whole answer again, corrected, as one JSON object and nothing else. The JSON schema is:

{schema}"""

_NO_ANSWER = {
    Finish.LENGTH: "The answer was cut off at the output limit",
    Finish.REFUSAL: "The model declined to answer",
    Finish.CONTENT_FILTER: "The provider's content filter cut the answer off",
}


@dataclass(frozen=True)
class StructuredAnswer[T: BaseModel]:
    value: T
    turn: ModelTurn
    rung: Rung  # how the shape was obtained
    repaired: bool


@dataclass(frozen=True)
class Problem:
    text: str
    reason: str = "invalid"  # see `InvalidAnswer`
    has_json: bool = True


def shape_of(schema: type[BaseModel]) -> Shape:
    return Shape(schema.__name__, loose_schema(schema), strict_schema(schema))


def instructions(shape: Shape) -> str:
    return _INSTRUCTIONS.format(schema=_written(shape))


def read[T: BaseModel](turn: ModelTurn, schema: type[T]) -> T | Problem:
    if turn.finish in _NO_ANSWER:
        said = f": {turn.text}" if turn.finish == Finish.REFUSAL and turn.text else ""
        return Problem(f"{_NO_ANSWER[turn.finish]}{said}.", reason=turn.finish)
    if turn.tool_calls:
        call = turn.tool_calls[0]
        if call.error:
            return Problem(call.error)
        found = json.dumps(call.arguments)
    else:
        found = find_json(turn.text)
        if found is None:
            return Problem("There is no JSON object in the answer.", has_json=False)
    try:
        return schema.model_validate_json(found)
    except ValidationError as error:
        return Problem(_listed(error))


def repair(call: ModelCall, plan: Plan, turn: ModelTurn, problem: Problem) -> ModelCall:
    """The question once more, with what was wrong. A cut answer only needs more room."""
    if problem.reason == Finish.LENGTH or plan.shape is None:
        return call
    arguments = [made["function"]["arguments"] for made in turn.raw.get("tool_calls") or []]
    said = turn.text or "\n".join(arguments) or "(nothing)"
    asked = _REPAIR.format(problems=problem.text, schema=_written(plan.shape))
    again = [{"role": "assistant", "content": said}, {"role": "user", "content": asked}]
    return replace(call, messages=[*call.messages, *again])


def _written(shape: Shape) -> str:
    return json.dumps(shape.loose, ensure_ascii=False)


def _listed(error: ValidationError) -> str:
    problems = error.errors(include_url=False, include_input=False)
    lines = [
        f"- {'.'.join(map(str, problem['loc'])) or 'the whole answer'}: {problem['msg']}"
        for problem in problems[:_MOST_PROBLEMS]
    ]
    if len(problems) > _MOST_PROBLEMS:
        lines.append(f"- and {len(problems) - _MOST_PROBLEMS} more")
    return "\n".join(lines)
