"""One view of a model request, whichever API it arrived through.

Behaviours decide from this view: which tools are offered, which schema is wanted and which tool
results are already in the conversation. Prompt wording is available but should rarely matter.
"""

import json
import re
from dataclasses import dataclass, field
from typing import Any, Literal

Wire = Literal["chat", "responses", "messages"]
Schema = dict[str, Any]

# "<!-- prompt: triage@3 -->", "prompt=triage version=3" and similar.
PROMPT_MARKER = re.compile(
    r"\bprompt\s*[:=]\s*[\"']?(?P<name>[\w./-]+)(?:\s*@\s*|\s+version\s*[:=]\s*)(?P<version>[\w.-]+)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: str  # JSON text, exactly as on the wire; it may be broken on purpose
    id: str = ""

    @property
    def parsed(self) -> dict[str, Any]:
        """The arguments as an object, or {} when they are not one."""
        try:
            value = json.loads(self.arguments or "{}")
        except json.JSONDecodeError:
            return {}
        return value if isinstance(value, dict) else {}


@dataclass(frozen=True)
class Message:
    role: str  # "system" | "user" | "assistant" | "tool"
    text: str
    tool_calls: tuple[ToolCall, ...] = ()
    call_id: str = ""  # on tool messages: the call this answers
    images: int = 0
    sealed: tuple[str, ...] = ()  # opaque reasoning the client sent back


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: Schema
    strict: bool = False


@dataclass(frozen=True)
class ToolChoice:
    mode: Literal["auto", "none", "required"] = "auto"
    name: str = ""  # set when one tool is forced


@dataclass(frozen=True)
class OutputFormat:
    kind: Literal["json_schema", "json_object"]
    name: str = ""
    schema: Schema = field(default_factory=dict)
    strict: bool = False


@dataclass(frozen=True)
class ToolResult:
    name: str
    arguments: dict[str, Any]
    text: str
    call_id: str

    @property
    def data(self) -> Any:
        """The result parsed as JSON, or None when it is plain text."""
        try:
            return json.loads(self.text)
        except json.JSONDecodeError:
            return None


@dataclass(frozen=True)
class ModelRequest:
    wire: Wire
    model: str
    messages: tuple[Message, ...]
    tools: tuple[Tool, ...] = ()
    tool_choice: ToolChoice = ToolChoice()
    parallel_calls: bool = True
    output: OutputFormat | None = None
    stream: bool = False
    effort: str | None = None
    max_output: int | None = None
    session_id: str = ""
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def system(self) -> str:
        return "\n\n".join(m.text for m in self.messages if m.role == "system")

    @property
    def last_user(self) -> str:
        return next((m.text for m in reversed(self.messages) if m.role == "user"), "")

    @property
    def told(self) -> str:
        """Everything that is no word of the model and no result: a long job is told how things
        stand once, and later only what has changed."""
        return "\n\n".join(m.text for m in self.messages if m.role == "user")

    @property
    def turn(self) -> int:
        """How many times the model has already spoken in this conversation."""
        return sum(m.role == "assistant" for m in self.messages)

    @property
    def prompt(self) -> tuple[str, str] | None:
        """Name and version when the system prompt carries a marker such as `prompt: triage@3`."""
        found = PROMPT_MARKER.search(self.system)
        return (found["name"], found["version"]) if found else None

    def tool(self, name: str) -> Tool | None:
        return next((tool for tool in self.tools if tool.name == name), None)

    def offers(self, *names: str) -> str | None:
        """The first of these tools that is on offer. Use it to accept alternative tool names."""
        return next((name for name in names if self.tool(name)), None)

    @property
    def free_to_call(self) -> bool:
        """Whether calling a tool is possible and the choice of tool is the model's own."""
        return bool(self.tools) and self.tool_choice.mode != "none" and self.wanted_schema is None

    def results(self, *names: str) -> list[ToolResult]:
        """Results so far, oldest first, optionally only from the named tools."""
        calls = {call.id: call for m in self.messages for call in m.tool_calls}
        found = []
        for message in self.messages:
            call = calls.get(message.call_id) if message.role == "tool" else None
            if call and (not names or call.name in names):
                found.append(ToolResult(call.name, call.parsed, message.text, call.id))
        return found

    @property
    def wanted_schema(self) -> Schema | None:
        """The schema the answer must satisfy: a response format, or the one forced tool."""
        if self.tool_choice.name:
            forced = self.tool(self.tool_choice.name)
            return forced.parameters if forced else None
        return self.output.schema if self.output and self.output.kind == "json_schema" else None

    def wants(self, *fields: str) -> bool:
        """Whether the requested schema has all of these top-level fields."""
        schema = self.wanted_schema
        return schema is not None and set(fields) <= set(schema.get("properties", {}))
