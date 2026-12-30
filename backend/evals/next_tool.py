"""Which tool comes next: measures the agents' prompts, the stall notice and every tool text.

The real agent is offered its tools through the gateway. Here they are listed in the message, so
that the same question can also be given to a person or an agent without that machinery.
"""

from collections.abc import Mapping
from functools import cache
from types import ModuleType
from typing import Any

from dobby.actions import tools as effects
from dobby.contract import StrandRole
from dobby.prompts.files import PromptFile
from dobby.prompts.registry import render
from dobby.tools import (
    browsing,
    evidence,
    files,
    finishing,
    keeping,
    reading,
    registering,
    running,
    writing,
)
from dobby.tools.builtin import LEAD

from .cases import Case, load

_MODULES: tuple[ModuleType, ...] = (
    browsing, effects, evidence, files, finishing, keeping, reading, registering, running, writing,
)  # fmt: skip
_ROLES = {
    "lead": StrandRole.LEAD,
    "direct_answer": StrandRole.LEAD,
    "assistant": StrandRole.ASSISTANT,
}
_AGENTS = {"lead": "lead", "lead.guided": "lead", "direct_answer": "direct_answer"} | {
    "assistant": "assistant"
}


@cache
def toolset() -> dict[str, Any]:
    """Dobby's own tools by name, in the order in which a model sees them."""
    found = {
        each.name: each
        for module in _MODULES
        for each in vars(module).values()
        if isinstance(each, type) and hasattr(each, "schema") and hasattr(each, "name")
    }
    return dict(sorted(found.items()))


def cases_for(prompt: str) -> tuple[Case, ...]:
    """The cases that say something about this prompt. Empty when none do."""
    cases = load("next_tool")
    if role := _AGENTS.get(prompt):
        return tuple(case for case in cases if case.input["role"] == role)
    if prompt == "stall":
        return tuple(case for case in cases if "stall" in case.input)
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
        if role in getattr(tool, "roles", LEAD) and name not in without
    ]


def ask(prompts: Mapping[str, PromptFile], case: Case, measured: str) -> tuple[str, str]:
    """The system and the user message. `prompts` has the words that are being tried."""
    agent = "lead.guided" if measured == "lead.guided" else case.text("role")
    state = prompts["state"]
    shown = render(state, {name: case.text(name) for name in state.inputs}).text
    parts = [
        "Your tools:\n" + "\n".join(_described(prompts, name) for name in offered(case)),
        f"The last steps:\n{case.text('recent')}",
        shown,
    ]
    if stall := case.input.get("stall"):
        parts.append(render(prompts["stall"], stall).text)
    parts.append("Which one tool do you call next, and with what as its main argument?")
    return prompts[agent].system, "\n\n".join(parts)


def _described(prompts: Mapping[str, PromptFile], name: str) -> str:
    fields = ", ".join(toolset()[name].schema.model_fields)
    return f"- {name}({fields}): {prompts[f'tool.{name}'].system}"
