"""Hold a relay answer to what a real provider would have been able to say."""

import json
from dataclasses import dataclass
from typing import Any

from jsonschema import Draft202012Validator

from ..request import ModelRequest, Schema, ToolCall
from ..usage import completion_tokens


@dataclass(frozen=True)
class Problem:
    message: str
    blocking: bool


def check_answer(
    request: ModelRequest, text: str, calls: tuple[ToolCall, ...], finish: str, strictness: str
) -> list[Problem]:
    """Problems with an answer.

    "provider" blocks only what a provider's own decoding rules out: unknown tools, broken JSON,
    ignored tool_choice, too many tokens, and schema violations in strict mode. A non-strict
    schema violation is something real models do, so it goes through and the client has to cope.
    "strict" blocks every problem. "off" blocks none.

    `finish` marks a turn that was cut off, so its text may be empty, too long or broken.
    """
    problems = _call_problems(request, calls)
    if not finish:
        problems += _text_problems(request, text, calls) + _length_problems(request, text, calls)
    if strictness == "provider":
        return problems
    return [Problem(problem.message, strictness == "strict") for problem in problems]


def _call_problems(request: ModelRequest, calls: tuple[ToolCall, ...]) -> list[Problem]:
    problems = []
    for call in calls:
        tool = request.tool(call.name)
        if tool is None:
            offered = ", ".join(tool.name for tool in request.tools) or "none"
            problems.append(Problem(f"No tool named {call.name!r}. On offer: {offered}.", True))
            continue
        problems += _json_problems(call.arguments, tool.parameters, tool.strict, call.name)
    choice = request.tool_choice
    if calls and choice.mode == "none":
        problems.append(Problem("tool_choice is 'none': answer without a tool call.", True))
    if not calls and choice.mode == "required":
        wanted = choice.name or "one of the tools"
        problems.append(Problem(f"tool_choice requires a call to {wanted}.", True))
    if choice.name and any(call.name != choice.name for call in calls):
        problems.append(Problem(f"tool_choice allows only {choice.name}.", True))
    if len(calls) > 1 and not request.parallel_calls:
        problems.append(Problem("parallel_tool_calls is false: make one call at a time.", True))
    return problems


def _text_problems(request: ModelRequest, text: str, calls: tuple[ToolCall, ...]) -> list[Problem]:
    if not text and not calls:
        return [Problem("The answer is empty.", True)]
    # With tool calls the turn is not the final answer yet, so the format does not apply.
    if request.output is None or calls:
        return []
    schema = request.output.schema if request.output.kind == "json_schema" else {"type": "object"}
    return _json_problems(text, schema, request.output.strict, "The response")


def _length_problems(
    request: ModelRequest, text: str, calls: tuple[ToolCall, ...]
) -> list[Problem]:
    tokens, limit = completion_tokens(text, calls), request.max_output
    if limit is None or tokens <= limit:
        return []
    message = (
        f"The answer is about {tokens:,} tokens and the request allows {limit:,}. Shorten it, or "
        "add --finish length to send it cut off."
    )
    return [Problem(message, True)]


def _json_problems(text: str, schema: Schema, strict: bool, subject: str) -> list[Problem]:
    try:
        value: Any = json.loads(text)
    except json.JSONDecodeError as error:
        return [Problem(f"{subject}: not valid JSON ({error}).", True)]
    errors = sorted(Draft202012Validator(schema).iter_errors(value), key=lambda e: e.json_path)
    return [Problem(f"{subject}: {e.json_path}: {e.message}", strict) for e in errors]
