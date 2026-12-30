"""How one request is phrased for one model, and how to phrase it when a part is refused."""

from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any

from dobby.contract import Provenance

from .errors import Feature
from .facts import Facts, Field
from .json_schema import Schema
from .preset import Preset
from .rejections import FeatureRejected
from .types import ModelCall

LEAST_OUTPUT = 1_024  # an answer that must be shorter than this is not worth paying for
_USUAL_OUTPUT = 8_192
_USUAL_OUTPUT_REASONING = 16_384  # thinking counts as output


class Rung(StrEnum):
    """Ways to get an answer in a given shape, from the most to the least reliable."""

    STRICT = "strict"
    LOOSE = "loose"
    TOOL = "tool"
    JSON = "json"
    PROMPT = "prompt"


LADDER = tuple(Rung)


@dataclass(frozen=True)
class Shape:
    """The answer wanted, for calls that need one in a given shape."""

    name: str
    loose: Schema
    strict: Schema | None


@dataclass(frozen=True)
class Plan:
    wire: str
    wire_is_fixed: bool
    max_output: int
    output_field: str
    native_tools: bool
    force_tools: bool
    parallel_field: bool
    stream_usage: bool
    temperature: float | None
    effort: str | None
    thinking: str | None = None  # Messages API: "adaptive" or "none"; None: not known
    return_thoughts: bool = True
    shape: Shape | None = None
    rung: Rung | None = None
    refused: frozenset[Feature] = frozenset()

    def without(self, rejection: FeatureRejected) -> Plan | None:
        """The next thing to try, or None when nothing is left to change."""
        feature = rejection.feature
        if feature in self.refused and feature not in _MAY_COME_AGAIN:
            return None
        plan = replace(self, refused=self.refused | {feature})
        if feature in _SMALL_CHANGES:
            return replace(plan, **_SMALL_CHANGES[feature])
        match feature:
            case Feature.CHAT if not self.wire_is_fixed:
                return replace(plan, wire="responses")
            case Feature.CHAT:
                return replace(plan, effort="none")
            case Feature.RESPONSES:
                # Chat was refused for thinking and calling tools at once, so give up thinking.
                effort = "none" if Feature.CHAT in self.refused else self.effort
                return replace(plan, wire="chat", wire_is_fixed=True, effort=effort)
            case Feature.OUTPUT_SIZE | Feature.CONTEXT | Feature.CREDIT:
                # A model that never says more is still of use. One without room for more is not.
                least = 1 if feature == Feature.OUTPUT_SIZE else LEAST_OUTPUT
                fits = least <= (rejection.limit or 0) < self.max_output
                return replace(plan, max_output=rejection.limit) if fits else None
            case Feature.SCHEMA | Feature.JSON_MODE:
                return plan.step_down()
            case Feature.TOOL_CHOICE | Feature.TOOLS:
                native = feature != Feature.TOOLS
                plan = replace(plan, force_tools=False, native_tools=self.native_tools and native)
                return plan.step_down() if self.rung == Rung.TOOL else plan
        return None

    def step_down(self) -> Plan | None:
        """The next way to get the shape, or None when there is none."""
        if self.rung is None or self.rung == Rung.PROMPT:
            return None
        lower = LADDER[LADDER.index(self.rung) + 1 :]
        return replace(self, rung=next(rung for rung in lower if self._can_use(rung)))

    def _can_use(self, rung: Rung) -> bool:
        if rung == Rung.TOOL:
            return self.native_tools and self.force_tools
        # The Messages API takes a schema only in the strict form, and has no mode for any JSON.
        return self.wire != "messages" or rung not in (Rung.LOOSE, Rung.JSON)


_MAY_COME_AGAIN = (Feature.SCHEMA, Feature.OUTPUT_SIZE)
_SMALL_CHANGES: dict[Feature, dict[str, Any]] = {
    Feature.MAX_TOKENS: {"output_field": "max_completion_tokens"},
    Feature.MAX_COMPLETION_TOKENS: {"output_field": "max_tokens"},
    Feature.TEMPERATURE: {"temperature": None},
    Feature.REASONING: {"effort": None, "thinking": "none"},
    Feature.THOUGHTS: {"return_thoughts": False},
    Feature.STREAM_USAGE: {"stream_usage": False},
    Feature.PARALLEL_TOOLS: {"parallel_field": False},
}


def make_plan(call: ModelCall, facts: Facts, preset: Preset, shape: Shape | None = None) -> Plan:
    stated = facts.known.get(Field.WIRE)
    wire = stated.value if stated else preset.wire_of(call.model_ref.partition("/")[2])
    native = wire == "messages"
    usual = _USUAL_OUTPUT_REASONING if facts.get(Field.REASONING) else _USUAL_OUTPUT
    limit = facts.get(Field.MAX_OUTPUT)
    wanted = call.max_output or usual
    effort = call.reasoning_effort if facts.get(Field.EFFORT) is not False else None
    if call.tools and (only := facts.get(Field.TOOL_EFFORT)):
        effort = only
    plan = Plan(
        wire=wire,
        wire_is_fixed=stated is not None and stated.provenance == Provenance.PERSON,
        max_output=min(wanted, limit) if limit else wanted,
        output_field=facts.get(Field.OUTPUT_FIELD) or preset.output_field,
        native_tools=facts.get(Field.TOOLS) is not False,
        force_tools=facts.get(Field.TOOL_CHOICE) is not False,
        parallel_field=facts.get(Field.PARALLEL_TOOLS) is not False,
        stream_usage=not preset.routes_providers and facts.get(Field.STREAM_USAGE) is not False,
        # The Messages API takes no temperature any more, for any model.
        temperature=None if native or facts.get(Field.TEMPERATURE) is False else call.temperature,
        effort=effort,
        thinking=facts.get(Field.THINKING) if native else None,
        return_thoughts=facts.get(Field.THOUGHTS) is not False,
        shape=shape,
    )
    return plan if shape is None else replace(plan, rung=_first_rung(plan, shape, facts))


def _first_rung(plan: Plan, shape: Shape, facts: Facts) -> Rung:
    if facts.get(Field.SCHEMA) is not False:
        if shape.strict is not None and facts.get(Field.STRICT) is not False:
            return Rung.STRICT
        if plan.wire != "messages":
            return Rung.LOOSE
    # Not knowing about tools is different from knowing that they do not work.
    if plan.native_tools and plan.force_tools and facts.get(Field.TOOLS):
        return Rung.TOOL
    no_json_mode = plan.wire == "messages" or facts.get(Field.JSON_MODE) is False
    return Rung.PROMPT if no_json_mode else Rung.JSON


def lessons_of(rejection: FeatureRejected, before: Plan) -> dict[Field, object]:
    """What a refusal says about the model, to be remembered for the next calls."""
    if not rejection.lasting:
        return {}
    match rejection.feature:
        case Feature.CHAT if before.wire_is_fixed:
            return {Field.TOOL_EFFORT: "none"}
        case Feature.CHAT:
            return {Field.WIRE: "responses"}
        case Feature.RESPONSES if Feature.CHAT in before.refused:
            return {Field.WIRE: "chat", Field.TOOL_EFFORT: "none"}
        case Feature.RESPONSES:
            return {Field.WIRE: "chat"}
        case Feature.OUTPUT_SIZE:
            return {Field.MAX_OUTPUT: rejection.limit}
        case Feature.CONTEXT:
            return {Field.CONTEXT: rejection.window}
        case Feature.MAX_TOKENS:
            return {Field.OUTPUT_FIELD: "max_completion_tokens"}
        case Feature.MAX_COMPLETION_TOKENS:
            return {Field.OUTPUT_FIELD: "max_tokens"}
        case Feature.REASONING:
            also = {Field.THINKING: "none"} if before.wire == "messages" else {}
            return {Field.EFFORT: False} | also
        case Feature.SCHEMA if before.rung == Rung.STRICT:
            return {Field.STRICT: False}
    return {Field(rejection.feature.value): False}
