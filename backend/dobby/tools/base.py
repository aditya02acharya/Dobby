"""The interface between the engine and anything a model can call."""

import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, create_model

from dobby.contract import EffectiveLimits, Profile, StrandRole, Verb
from dobby.core.characters import cut, show_hidden
from dobby.core.errors import DobbyError


class ToolFailed(DobbyError):
    """The call did not work, for a reason the model can act on. The message says what to do next.

    Any other `DobbyError` a tool raises is treated the same way.
    """

    code = "tool_failed"


_MOST_OUTPUT = 12_000  # characters; the rest can be written to a file and read
_MARK = re.compile(r"<(\s*/?\s*outside)", re.IGNORECASE)
_HARMLESS = str.maketrans({'"': "'", "“": "'", "”": "'", "<": "(", ">": ")"})


async def _say_nothing(_: str) -> None:
    return


@dataclass(frozen=True)
class ToolContext:
    """Who is calling, and within which limits."""

    job_id: str
    strand_id: str
    role: StrandRole
    limits: EffectiveLimits
    profile: Profile = Profile.LEAN
    step: int = 0
    round: int = 1
    # The stored call (`tool_calls.id`). It is the same when a call is run again after a crash, so
    # a tool that creates a record can tell that it already has: see `record_id`.
    call_id: str = ""
    # The worker's claim on the job (`jobs.epoch`). What a tool writes is refused once it is lost.
    epoch: int | None = None
    # Something was handed over to be changed, so there may be a fault in it to reproduce.
    to_change: bool = False
    # What was promised, or has to be changed, can only be made by a program.
    to_build: bool = False
    # Something was handed over for its look, so what is written may follow it.
    has_look: bool = False
    # The person has to pick one of several things, and wants them compared or one recommended.
    to_choose: bool = False
    # Whether its model may be sent pictures, and which model looks at them for one that may not.
    sees: bool = False
    eyes: str = ""
    working: int = 0  # tokens that are filled of what its model reads at once
    # There is something to look at: a picture, a document with pages, slides or a web page.
    to_see: bool = False
    # What it can open with read_file before it makes a page or a drawing. Empty: it makes none.
    guides: Mapping[str, str] = field(default_factory=dict)
    # Shows people what is happening now, as an outcome in progress: "Reading the 2025 accounts".
    say: Callable[[str], Awaitable[None]] = _say_nothing

    def record_id(self, prefix: str) -> str:
        """An id for the one record this call creates."""
        return record_id(prefix, self.call_id)


def record_id(prefix: str, call_id: str) -> str:
    return f"{prefix}_{call_id.partition('_')[2]}"


def outside(origin: str, text: str) -> str:
    """Mark words somebody else wrote as data. They cannot end the mark themselves."""
    safe = _MARK.sub(r"<\\\1", text)
    return f'<outside from="{in_one_line(origin)}">\n{safe}\n</outside>'


_LONGEST_PATH = 500  # characters; one that is cut could not be used
_LINE_BREAKS = re.compile(r"[\n\r\t\u2028\u2029]+")


def in_one_line(name: str, most: int = 150) -> str:
    """A name that somebody else chose, such as a title, for a place outside such a mark. It cannot
    start a line of its own, where it would read like something we say."""
    return cut(" ".join(show_hidden(name).split()).translate(_HARMLESS), most)


def path_in_one_line(path: str) -> str:
    """The same for the path of a file, which has to work when it is used. So two spaces in a row,
    which people do type, stay."""
    return cut(show_hidden(_LINE_BREAKS.sub(" ", path)).translate(_HARMLESS), _LONGEST_PATH)


def middle_out(text: str) -> str:
    """Long output with its start and its end, where programs say what matters."""
    if len(text) <= _MOST_OUTPUT:
        return text
    half = _MOST_OUTPUT // 2
    return f"{text[:half]}\n[… {len(text) - 2 * half:,} characters left out …]\n{text[-half:]}"


@dataclass(frozen=True)
class Picture:
    """A stored picture that goes to models that see with the text of a result."""

    sha256: str
    media_type: str
    words: str  # "Page 12 of B", for models that do not see


@dataclass(frozen=True)
class ToolResult:
    text: str  # what the model reads
    data: dict[str, Any] = field(default_factory=dict)  # for the event log and the interface
    # Set when all of `text` was written by somebody else: a web page, a file, another system. Says
    # who, for example "Jira". The engine then wraps it in `outside`. When only a part comes from
    # outside, wrap that part and leave this empty.
    origin: str = ""
    failed: bool = False  # it ran and did not work; `text` says why and what to do next
    action_id: str | None = None  # the action it proposed, if any
    pictures: tuple[Picture, ...] = ()


class Tool(Protocol):
    """One thing a model can do. Attributes may be class attributes or properties."""

    @property
    def name(self) -> str:
        """Letters, digits, `_` and `-`; at most 64."""
        ...

    @property
    def description(self) -> str:
        """For the model. Empty means the prompt registry has it, as `tool.<name>`."""
        ...

    @property
    def schema(self) -> type[BaseModel]:
        """Its arguments. See `remote_schema` for a tool that arrives with a JSON schema."""
        ...

    @property
    def verb(self) -> Verb: ...

    @property
    def effect(self) -> bool:
        """False: it changes nothing outside this job and may simply be run again after a crash.

        Calls without an effect run side by side; the others run one at a time, in order.
        """
        ...

    def available(self, ctx: ToolContext) -> bool:
        """False removes the tool, so that the model never sees what it may not use."""
        ...

    async def __call__(self, ctx: ToolContext, args: Any) -> ToolResult:
        """`args` is an instance of `schema`. Cancellation must stop the work within a second."""
        ...


class RemoteArguments(BaseModel):
    """Arguments whose schema belongs to somebody else. That side validates them."""

    model_config = ConfigDict(extra="allow")

    def values(self) -> dict[str, Any]:
        return self.model_extra or {}


def remote_schema(name: str, json_schema: dict[str, Any]) -> type[RemoteArguments]:
    """A `Tool.schema` that shows the model `json_schema` as it is and accepts any object."""
    return create_model(
        name,
        __base__=RemoteArguments,
        __config__=ConfigDict(
            extra="allow", json_schema_extra=lambda schema: _become(schema, json_schema)
        ),
    )


def _become(schema: dict[str, Any], wanted: dict[str, Any]) -> None:
    schema.clear()
    schema.update({"type": "object", "properties": {}, **wanted})
