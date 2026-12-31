"""Trying a model on a few tiny tasks, to know instead of believe what it can do."""

import base64
import struct
import zlib
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel

from dobby.contract import ModelInfo, Profile, SpendPurpose

from .client import ModelClient
from .errors import ImagesUnsupported, InvalidAnswer, ModelError, ModelInterrupted, ModelUnavailable
from .facts import Field
from .plan import Rung
from .registry import ModelRegistry
from .types import ModelCall, ToolSpec

_MOST_OUTPUT = 2_048  # a model that reasons needs some of it before it says a word
_NO_ARGUMENT = {"type": "object", "properties": {}, "additionalProperties": False}
_WEATHER = ToolSpec(
    "get_weather",
    "Get the current weather in a city.",
    {
        "type": "object",
        "properties": {"city": {"type": "string", "description": "Name of the city"}},
        "required": ["city"],
        "additionalProperties": False,
    },
)
_TIME = ToolSpec("get_time", "Get the current time in UTC.", _NO_ARGUMENT)


class _Book(BaseModel):
    title: str
    author: str
    year: int


@dataclass
class _Findings:
    facts: dict[Field, Any] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    needs_guidance: bool = False


class Probe:
    def __init__(self, client: ModelClient, registry: ModelRegistry) -> None:
        self._client = client
        self._registry = registry

    async def run(self, ref: str) -> ModelInfo:
        """Costs about as much as one short answer, and counts against the day's limit.

        Raises BudgetExceeded and ModelNotAllowed. Whatever else goes wrong is a finding.
        """
        # An old lesson or finding would keep the model from being tried in that way again.
        await self._registry.forget_findings(ref)
        claims_vision = (await self._registry.get(ref)).vision.value
        findings = _Findings()
        try:
            await self._text(ref, findings)
            await self._one_tool(ref, findings)
            await self._several_tools(ref, findings)
            await self._shape(ref, findings)
            if claims_vision:
                await self._image(ref, findings)
        except (ModelError, ModelUnavailable, ModelInterrupted) as error:
            findings.notes.append(f"The test ended early. {error.message}")
        else:
            profile = Profile.GUIDED if findings.needs_guidance else Profile.LEAN
            small = (await self._registry.known(ref)).facts.has_small_context
            findings.facts[Field.PROFILE] = Profile.GUIDED if small else profile
        return await self._registry.record_probe(ref, findings.facts, findings.notes)

    async def _text(self, ref: str, findings: _Findings) -> None:
        call = _call(ref, "Answer with the single word: ready")
        turn = await self._client.complete(call)
        if not turn.text.strip():
            findings.notes.append("It gave an empty answer to a simple question.")
        if not turn.usage.reported:
            findings.notes.append(
                "It does not report how much was used, so each call counts at the most it can cost."
            )
        if turn.model:
            findings.notes += [note for note in turn.notes if turn.model in note]

    async def _one_tool(self, ref: str, findings: _Findings) -> None:
        call = _call(ref, "Use get_weather to look up the weather in Lisbon.", _WEATHER)
        turn = await self._client.complete(call)
        native = await self._still(ref, Field.TOOLS)
        good = [c for c in turn.tool_calls if c.error is None and c.arguments.get("city")]
        findings.facts[Field.TOOLS] = native and bool(good)
        if not native:
            findings.notes.append(
                "The gateway has no tool calling for this model. "
                + ("It can use tools described in the text." if good else "It used no tool.")
            )
        elif not good:
            findings.notes.append("It did not call a tool correctly when it was asked to.")
        findings.needs_guidance |= not (native and good)

    async def _several_tools(self, ref: str, findings: _Findings) -> None:
        task = "In one step, call get_weather for Lisbon and also get_time. Call both together."
        turn = await self._client.complete(_call(ref, task, _WEATHER, _TIME))
        together = len({call.name for call in turn.tool_calls if call.error is None}) == 2
        findings.facts[Field.PARALLEL_TOOLS] = together
        if not together:
            findings.notes.append("It calls one tool at a time.")

    async def _shape(self, ref: str, findings: _Findings) -> None:
        call = _call(ref, "Which novel has a captain named Ahab? Give title, author and year.")
        try:
            answer = await self._client.structured_answer(call, _Book)
        except InvalidAnswer as error:
            findings.facts[Field.SCHEMA] = False
            findings.notes.append(f"It could not fill in a simple form. {error.message}")
            findings.needs_guidance = True
            return
        by_schema = answer.rung in (Rung.STRICT, Rung.LOOSE) and not answer.repaired
        findings.facts[Field.SCHEMA] = by_schema
        if not by_schema:
            how = {Rung.TOOL: "a tool call", Rung.JSON: "JSON mode"}
            findings.notes.append(
                f"It fills in forms through {how.get(answer.rung, 'instructions in the text')}"
                f"{', after a correction' if answer.repaired else ''}."
            )
        findings.needs_guidance |= answer.repaired

    async def _image(self, ref: str, findings: _Findings) -> None:
        call = _call(ref, "")
        call.messages = [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Which colour is this? Answer with one word."},
                    {"type": "image_url", "image_url": {"url": _red_square()}},
                ],
            }
        ]
        try:
            turn = await self._client.complete(call)
        except ImagesUnsupported:
            findings.facts[Field.VISION] = False
            findings.notes.append("It is said to see images, but its gateway refuses them.")
            return
        findings.facts[Field.VISION] = True
        if "red" not in turn.text.lower():
            findings.notes.append("It accepts images, but it did not recognise a red square.")

    async def _still(self, ref: str, field: Field) -> bool:
        """Whether nothing was learned against it during this test."""
        return (await self._registry.known(ref)).facts.get(field) is not False


def _call(ref: str, task: str, *tools: ToolSpec) -> ModelCall:
    return ModelCall(
        model_ref=ref,
        messages=[{"role": "user", "content": task}],
        purpose=SpendPurpose.PROBE,
        prompts=(),
        tools=list(tools),
        max_output=_MOST_OUTPUT,
    )


def _red_square(size: int = 64) -> str:
    """A PNG as a data URL."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        check = zlib.crc32(kind + data)
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", check)

    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    rows = (b"\x00" + b"\xdc\x14\x14" * size) * size
    image = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )
    return f"data:image/png;base64,{base64.b64encode(image).decode()}"
