"""Show a request to whoever plays the model."""

import json
import time
from difflib import unified_diff
from operator import attrgetter
from typing import Any

from ..request import Message, ModelRequest, Tool
from ..usage import prompt_tokens
from .conversation import Change, compare
from .store import Closed, Pending


def full_page(pending: Pending) -> str:
    request = pending.request
    sections = [_header(pending, request), _expected(request), _system(request)]
    sections += [_tools(list(request.tools))] if request.tools else []
    conversation = [message for message in request.messages if message.role != "system"]
    sections += [_message(message, n) for n, message in enumerate(conversation, 1)]
    return "\n\n".join([*sections, _how_to_answer(pending, request)]) + "\n"


def compact_page(pending: Pending, previous: Closed) -> str:
    """Only what changed since the previous turn of the same conversation."""
    request, old = pending.request, previous.pending.request
    earlier = f"#{previous.pending.n}"
    sections = [f"{_header(pending, request)}\nContinues {earlier}; use --full to see everything."]
    expected = attrgetter("output", "tool_choice", "parallel_calls")
    if expected(request) != expected(old):
        sections.append(_expected(request))
    elif request.output:
        sections.append(f"## Expected answer\n\nSame format as {earlier}.")
    if request.system != old.system:
        sections.append(f"## System prompt (edited)\n\n{_edit(old.system, request.system)}")
    sections += _tool_changes(request, old)
    changes = compare(request, previous)
    if same := [change.position for change in changes if change.kind == "same"]:
        sections.append(f"Unchanged messages: {_ranges(same)}")
    sections += [_change(change) for change in changes if change.kind != "same"]
    return "\n\n".join([*sections, _how_to_answer(pending, request)]) + "\n"


def _header(pending: Pending, request: ModelRequest) -> str:
    left = max(0, round((pending.expires_at - time.time()) / 60))
    facts = [
        "Responses API" if request.wire == "responses" else "Chat Completions",
        f"about {prompt_tokens(request):,} tokens",
        f"answer within {left} min",
    ]
    if request.max_output:
        facts.append(f"at most {request.max_output:,} output tokens")
    if request.effort:
        facts.append(f"effort {request.effort}")
    if request.session_id:
        facts.append(f"session {request.session_id}")
    return f"# Request {pending.n} for relay/{pending.model}\n\n{' · '.join(facts)}"


def _expected(request: ModelRequest) -> str:
    lines = ["## Expected answer", ""]
    choice = request.tool_choice
    if choice.name:
        lines.append(f"You must call the tool `{choice.name}`.")
    elif choice.mode == "required":
        lines.append("You must call a tool.")
    elif request.tools and choice.mode == "auto":
        lines.append("Text, or one or more tool calls.")
    else:
        lines.append("Text.")
    if not request.parallel_calls:
        lines.append("At most one tool call per turn.")
    if request.output and request.output.kind == "json_object":
        lines.append("The text must be a JSON object.")
    elif request.output:
        strict = " (strict)" if request.output.strict else ""
        lines.append(f"The text must be JSON matching `{request.output.name}`{strict}:")
        lines += ["", _fence(_pretty(request.output.schema), "json")]
    return "\n".join(lines)


def _system(request: ModelRequest) -> str:
    return f"## System prompt\n\n{request.system or '(none)'}"


def _tools(tools: list[Tool], title: str = "Tools") -> str:
    return "\n\n".join([f"## {title} ({len(tools)})", *map(_tool, tools)])


def _tool(tool: Tool) -> str:
    strict = " (strict)" if tool.strict else ""
    schema = json.dumps(tool.parameters, ensure_ascii=False)
    return f"### {tool.name}{strict}\n\n{tool.description}\n\n{_fence(schema, 'json')}"


def _tool_changes(request: ModelRequest, old: ModelRequest) -> list[str]:
    changed = [tool for tool in request.tools if tool != old.tool(tool.name)]
    gone = [tool.name for tool in old.tools if not request.tool(tool.name)]
    sections = [_tools(changed, "New or changed tools")] if changed else []
    if gone:
        sections.append(f"Tools no longer on offer: {', '.join(gone)}")
    if not changed and not gone and request.tools:
        sections.append(f"Tools unchanged: {', '.join(tool.name for tool in request.tools)}")
    return sections


def _message(message: Message, position: int, note: str = "") -> str:
    title = {"tool": f"tool result for {message.call_id}"}.get(message.role, message.role)
    parts = [f"## Message {position}: {title}{note}"]
    if message.text:
        parts.append(message.text)
    if message.images:
        parts.append(f"[{message.images} image(s), not shown here; see the JSON file]")
    for call in message.tool_calls:
        parts.append(f"Called `{call.name}` ({call.id}):\n\n{_fence(call.arguments, 'json')}")
    return "\n\n".join(parts)


def _change(change: Change) -> str:
    if change.kind == "yours":
        calls = ", ".join(f"{call.name} = {call.id}" for call in change.message.tool_calls)
        return f"## Message {change.position}: your last answer{f' ({calls})' if calls else ''}"
    if change.kind == "edited" and change.before and not change.message.tool_calls:
        edit = _edit(change.before.text, change.message.text)
        return f"## Message {change.position}: {change.message.role} (edited)\n\n{edit}"
    return _message(change.message, change.position, " (new)")


def _edit(before: str, after: str) -> str:
    """A diff, unless reading the new text is quicker."""
    lines = unified_diff(before.splitlines(), after.splitlines(), lineterm="", n=1)
    diff = "\n".join(list(lines)[2:])
    return _fence(diff, "diff") if len(diff) < len(after) else after


def _how_to_answer(pending: Pending, request: ModelRequest) -> str:
    n = pending.n
    ways = []
    if request.output and not request.tool_choice.name:
        ways.append(f"relay answer {n} --json answer.json")
    elif request.tool_choice.mode != "required":
        ways.append(f"relay answer {n} --text '...'")
    if request.tools and request.tool_choice.mode != "none":
        name = request.tool_choice.name or request.tools[0].name
        ways.append(f"relay answer {n} --tool {name} '{{...}}'")
    return f"---\nAnswer with: {'   or   '.join(ways)}"


def _pretty(value: Any) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False)


def _fence(text: str, language: str) -> str:
    """Longer than any fence inside the text, so content cannot break out of its block."""
    marks = "```"
    while marks in text:
        marks += "`"
    return f"{marks}{language}\n{text}\n{marks}"


def _ranges(numbers: list[int]) -> str:
    groups: list[list[int]] = []
    for number in numbers:
        if groups and number == groups[-1][-1] + 1:
            groups[-1].append(number)
        else:
            groups.append([number])
    return ", ".join(str(g[0]) if len(g) == 1 else f"{g[0]}-{g[-1]}" for g in groups)
