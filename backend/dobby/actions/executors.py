"""What it takes to carry out one kind of action."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol

from dobby.contract import Verb
from dobby.core.errors import DobbyError, Invalid


class EffectFailed(DobbyError):
    """It certainly did not happen, so it may be proposed again."""

    code = "effect_failed"
    status = 502


class EffectUnknown(DobbyError):
    """It may or may not have happened, so it must not be repeated."""

    code = "effect_unknown"
    status = 502


@dataclass(frozen=True)
class Attachment:
    """A file as it was when the action was proposed. The hash is what is approved and sent."""

    name: str
    media_type: str
    size_bytes: int
    sha256: str


@dataclass(frozen=True)
class Prepared:
    """What a request amounts to, worked out by our code and never taken from the model."""

    payload: dict[str, Any]  # complete and normalised: `execute` needs nothing else
    verb: Verb
    title: str
    destination: str
    preview: str  # exactly what the other side would receive
    definition: str  # hash of what this tool does; an approval ends when it changes
    destination_note: str = ""
    reversible: bool = False
    attachments: tuple[Attachment, ...] = ()
    # Credentials, sealed, by a name of the executor's choice. Nobody is shown them, so `payload`
    # and `preview` say that they are there.
    secrets: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Order:
    """An approved action, read back from the bytes that were approved."""

    action_id: str  # also the idempotency key
    job_id: str
    payload: dict[str, Any]
    definition: str
    attachments: tuple[Attachment, ...]
    secrets: dict[str, str]


class Finding(StrEnum):
    HAPPENED = "happened"
    DID_NOT_HAPPEN = "did_not_happen"
    CANNOT_TELL = "cannot_tell"


@dataclass(frozen=True)
class Verification:
    finding: Finding
    detail: str = ""


CANNOT_TELL = Verification(Finding.CANNOT_TELL)


class Executor(Protocol):
    """Carries out one kind of action. It holds no state and never decides whether it may."""

    @property
    def tool(self) -> str:
        """Its name in the ledger."""
        ...

    async def prepare(self, job_id: str, request: dict[str, Any]) -> Prepared:
        """Check the request and work out exactly what would happen. Changes nothing outside.

        Raises `Invalid`, or another `DobbyError` whose message tells the agent what to change.
        """
        ...

    async def objection(self, order: Order) -> str | None:
        """Why the approval no longer covers this, just before it runs. None if it still does."""
        ...

    async def execute(self, order: Order) -> str:
        """Do it, once, and return the receipt. Never retries.

        Raises `EffectFailed` only when it certainly did not happen. Every other exception is
        taken to mean that nobody knows.
        """
        ...

    async def verify(self, order: Order) -> Verification:
        """Find out whether it happened, without doing it again."""
        ...


@dataclass(frozen=True)
class Executors:
    by_tool: dict[str, Executor] = field(default_factory=dict)

    @classmethod
    def of(cls, executors: Iterable[Executor]) -> Executors:
        return cls({executor.tool: executor for executor in executors})

    def get(self, tool: str) -> Executor:
        if executor := self.by_tool.get(tool):
            return executor
        known = ", ".join(sorted(self.by_tool)) or "none"
        raise Invalid(f'There is no action called "{tool}". Available: {known}.')
