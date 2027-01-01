"""Which tool comes next: measures the agents' prompts, what they start from, the notices and
every tool text.

The real agent is offered its tools through the gateway. Here they are listed in the message, so
that the same question can also be given to a person or an agent without that machinery.
"""

from collections.abc import Mapping
from functools import cache
from types import ModuleType
from typing import Any, get_args

from pydantic.fields import FieldInfo

from dobby.actions import tools as effects
from dobby.contract import StrandRole
from dobby.prompts.files import PromptFile
from dobby.prompts.registry import render
from dobby.tools import (
    assistants,
    browsing,
    evidence,
    files,
    finishing,
    keeping,
    looking,
    looking_back,
    reading,
    registering,
    repairing,
    running,
    viewing,
    weighing,
    writing,
)
from dobby.tools.builtin import LEAD

from .cases import Case, load

_MODULES: tuple[ModuleType, ...] = (
    assistants, browsing, effects, evidence, files, finishing, keeping, looking,
    looking_back, reading, registering, repairing, running, viewing, weighing, writing,
)  # fmt: skip
CASES = (
    "next_tool", "repair_first_step", "looks_first_step", "assistant", "state", "kept", "view",
    "notices", "whole_call",
)  # fmt: skip
OPENINGS = ("state", "kept", "view")  # what they expect hangs on what only the opening has
STANDS = ("opening", "now")
NOTICES = ("cut_off", "nudge", "wrap_up", "write_down")  # one is named by `notice` in a case
_ROLES = {
    "lead": StrandRole.LEAD,
    "direct_answer": StrandRole.LEAD,
    "assistant": StrandRole.ASSISTANT,
}
_AGENTS = {"lead": "lead", "lead.guided": "lead", "direct_answer": "direct_answer"} | {
    "assistant": "assistant"
}


_MAIN = "Which one tool do you call next, and with what as its main argument?"
_CALL = (
    "You call {tool} now. `input` is one JSON object with all of its arguments by name, and not "
    "only the main one. Leave out those that you would not use."
)
_LACKS = {"lead.guided": {"keep_in_view", "direct_assistants"}}  # not given to such a model


@cache
def toolset() -> dict[str, Any]:
    """Dobby's own tools by name, in the order in which a model sees them."""
    found = {
        each.name: each
        for module in _MODULES
        for each in vars(module).values()
        if isinstance(each, type)
        and hasattr(each, "schema")
        and hasattr(each, "name")
        and each is not writing.WriteInALook  # the same tool, see `_described`
    }
    return dict(sorted(found.items()))


def cases_for(prompt: str) -> tuple[Case, ...]:
    """The cases that say something about this prompt. Empty when none do."""
    cases = tuple(case for file in CASES for case in load(file))
    if role := _AGENTS.get(prompt):
        own = [case for case in cases if case.input["role"] == role]
        lacks = _LACKS.get(prompt, set())
        return tuple(case for case in own if not lacks.issuperset(case.expect["tools"]))
    if prompt in STANDS:
        return tuple(case for file in OPENINGS for case in load(file))
    if prompt == "stall":
        return tuple(case for case in cases if "stall" in case.input)
    if prompt in NOTICES:
        return tuple(case for case in cases if case.text("notice") == prompt)
    tool = prompt.removeprefix("tool.")
    if tool != prompt and tool in toolset():
        return tuple(case for case in cases if tool in offered(case))
    return ()


def offered(case: Case) -> list[str]:
    role = _ROLES[case.text("role")]
    without = case.input.get("without", [])
    return [
        name
        for name, tool in toolset().items()
        if role in getattr(tool, "roles", LEAD)
        and name not in without
        # It is only there when something was handed over to be changed.
        and (name != "reproduce" or ", change (" in case.text("material"))
        # It is only there when the person has to choose.
        and (name != "weigh_options" or case.input.get("to_choose", False))
        # It is only there for a model that sees, or that has one that sees beside it.
        and (name != "look_at" or case.input.get("sees", False))
    ]


def ask(prompts: Mapping[str, PromptFile], case: Case, measured: str) -> tuple[str, str]:
    """The system and the user message. `prompts` has the words that are being tried."""
    agent = "lead.guided" if measured == "lead.guided" else case.text("role")
    tools = [name for name in offered(case) if name not in _LACKS.get(measured, ())]
    given = case.input | {"request": _request(case)}
    if case.text("role") == "assistant":
        given |= {"deliverables": ""}  # only the lead is shown the files that were promised
    opening, now = (
        render(
            prompts[name], {each: str(given.get(each, "")) for each in prompts[name].inputs}
        ).text
        for name in STANDS
    )
    parts = [
        "Your tools:\n" + "\n".join(_described(prompts, name, case) for name in tools),
        opening,
        f"The last steps:\n{case.text('recent')}",
        now,
    ]
    if stall := case.input.get("stall"):
        parts.append(render(prompts["stall"], stall).text)
    if notice := case.text("notice"):
        parts.append(render(prompts[notice], {}).text)
    calls = case.text("calls")
    parts.append(_CALL.format(tool=calls) if calls else _MAIN)
    system = prompts[agent].system
    if case.text("role") == "lead":
        is_older = "(interactive" in case.text("deliverables")
        words = render(prompts["form.words"], {"guide": "", "no_pages": "yes"}).text
        system += f"\n\n{prompts['interactive_page'].system if is_older else words}"
    return system, "\n\n".join(parts)


def _request(case: Case) -> str:
    what = "assignment" if case.text("role") == "assistant" else "request"
    return f"<{what}>\n{case.text(what)}\n</{what}>"


def _field(name: str, field: FieldInfo, case: Case) -> str:
    """With what its schema says, where all of the arguments are asked for."""
    if not case.text("calls"):
        return name
    parts = [
        each.model_fields for each in get_args(field.annotation) if hasattr(each, "model_fields")
    ]
    holds = f" (a list of objects with {', '.join(parts[0])})" if parts else ""
    return f"{name}{holds}: {field.description}" if field.description else f"{name}{holds}"


def _described(prompts: Mapping[str, PromptFile], name: str, case: Case) -> str:
    has_look = ", look (" in case.text("material")
    is_writing = name == writing.WriteInALook.name
    tool = writing.WriteInALook if has_look and is_writing else toolset()[name]
    fields = ", ".join(
        _field(field, about, case) for field, about in tool.schema.model_fields.items()
    )
    return f"- {name}({fields}): {prompts[f'tool.{name}'].system}"
