"""The tools an agent has at one step, and how they are described to its model."""

from collections.abc import Container, Iterable
from dataclasses import dataclass, replace

from dobby.core.tokens import json_tokens
from dobby.gateway.types import ToolSpec
from dobby.prompts.registry import Prompts, RenderedPrompt

from .base import Tool, ToolContext
from .schema import short_schema

# What a job can least do without comes first. A model that reads little gets as many as fit.
_MOST_NEEDED = (
    "submit", "recall", "write_deliverable", "read_file", "search_web", "open_page", "cite",
    "weigh_options",
    "read_source", "open_point", "edit_deliverable", "list_files", "run_code", "register_file",
    "reproduce", "propose_email", "record_conflict", "propose_request", "keep_in_view", "take_note",
)  # fmt: skip
# And where the result can only come out of a program, such as a workbook or a repaired file.
_TO_BUILD = ("submit", "recall", "read_file", "run_code", "register_file", "reproduce")
_SHARE = 0.35  # of the window at most, for the descriptions of all tools


@dataclass(frozen=True)
class Toolbox:
    by_name: dict[str, Tool]
    specs: list[ToolSpec]  # always in the same order, so that gateways can cache them
    prompts: tuple[RenderedPrompt, ...] = ()  # the descriptions that came from the registry
    left_out: tuple[str, ...] = ()  # for want of room

    @classmethod
    def for_agent(
        cls, tools: Iterable[Tool], ctx: ToolContext, prompts: Prompts, model: str, window: int
    ) -> Toolbox:
        """What the limits rule out is left out, so that the model does not try it.

        `window` is how many tokens the model can read at once.
        """
        chosen: dict[str, Tool] = {}
        for tool in sorted(tools, key=lambda tool: tool.name):
            if tool.available(ctx):
                chosen.setdefault(tool.name, tool)
        described = {
            name: prompts.render(f"tool.{name}", model=model)
            for name, tool in chosen.items()
            if not tool.description
        }
        specs = [
            ToolSpec(
                name,
                described[name].text if name in described else tool.description,
                short_schema(tool.schema.model_json_schema()),
            )
            for name, tool in chosen.items()
        ]
        order = (*_TO_BUILD, *_MOST_NEEDED) if ctx.to_build else _MOST_NEEDED
        fitting = _fitting(specs, order, int(window * _SHARE))
        return cls(
            {name: tool for name, tool in chosen.items() if name in fitting},
            [spec for spec in specs if spec.name in fitting],
            tuple(prompt for name, prompt in described.items() if name in fitting),
            tuple(name for name in chosen if name not in fitting),
        )

    def only(self, names: Container[str]) -> Toolbox:
        """The same, with fewer tools."""
        tools = {name: tool for name, tool in self.by_name.items() if name in names}
        return replace(self, by_name=tools, specs=[s for s in self.specs if s.name in names])


def spec_tokens(spec: ToolSpec) -> int:
    return json_tokens([spec.name, spec.description, spec.parameters]) + 10


def _fitting(specs: Iterable[ToolSpec], wanted: Iterable[str], room: int) -> set[str]:
    order = {name: position for position, name in enumerate(dict.fromkeys(wanted))}
    fitting = set()
    for spec in sorted(specs, key=lambda spec: order.get(spec.name, len(order))):
        size = spec_tokens(spec)
        if size <= room:
            fitting.add(spec.name)
            room -= size
    return fitting
