"""The services the engine works with, and what every part of it does with them."""

from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from dobby.actions.ledger import Actions
from dobby.actions.policy import Policy
from dobby.budget.errors import PriceUnknown
from dobby.budget.ledger import Budget
from dobby.checks import Checks, Gate
from dobby.checks.digest import Digests
from dobby.connections.service import Connections
from dobby.contract import ModelInfo, Phase
from dobby.core.clock import Clock
from dobby.core.errors import DobbyError, LimitReached, NotFound, Unavailable
from dobby.deliverables.looks.service import Looks
from dobby.deliverables.service import Deliverables
from dobby.gateway.client import ModelClient
from dobby.gateway.errors import InvalidAnswer, ModelError, ModelNotAllowed
from dobby.gateway.registry import ModelRegistry
from dobby.jobs.rounds import Rounds
from dobby.learning.using import KeptInJobs
from dobby.organisation.preferences import Preferences
from dobby.prompts.registry import Prompts
from dobby.sources.library import Sources
from dobby.store.blobs import Blobs
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import JobRow, StrandRow
from dobby.tools.base import Tool
from dobby.tools.workcopy import WorkCopies

from .lease import Lease, Leases

MAX_REPAIRS = 2  # how often checks send work back before the result goes out with its gaps
UNKNOWN_WINDOW = 32_000  # tokens; what we count on when nobody says how much a model can read


class ModelUnfit(DobbyError):
    """The model of the job cannot do it, or is not there any more. A person has to choose."""

    code = "model_unfit"


class DatabaseGone(DobbyError):
    """It went away in the middle of something. Trying the same again is right, but not for ever:
    whoever can write that down has the database back."""

    code = "database_gone"

    def __init__(self) -> None:
        super().__init__("The database could not be reached.")


class Suspended(Exception):
    """A tool cannot go on, for a reason that stops the whole job. The call stays open."""

    def __init__(self, cause: DobbyError) -> None:
        super().__init__(cause.message)
        self.cause = cause


NEEDS_ANOTHER_MODEL = (PriceUnknown, ModelError, ModelNotAllowed, ModelUnfit)


def stops_the_job(error: DobbyError) -> bool:
    if isinstance(error, InvalidAnswer):
        return False  # a different question may well be answered
    return isinstance(error, (Unavailable, LimitReached, *NEEDS_ANOTHER_MODEL))


@dataclass(frozen=True)
class Kit:
    database: Database
    blobs: Blobs
    events: EventLog
    clock: Clock
    leases: Leases
    preferences: Preferences
    prompts: Prompts
    models: ModelClient
    catalogue: ModelRegistry
    budget: Budget
    policy: Policy
    actions: Actions
    connections: Connections
    deliverables: Deliverables
    looks: Looks
    checks: Checks
    gate: Gate
    digests: Digests
    rounds: Rounds
    kept: KeptInJobs
    sources: Sources
    work_copies: WorkCopies
    tools: tuple[Tool, ...]  # every built-in tool; who may use which is decided for each step


class Hold:
    """One job while this worker holds it."""

    def __init__(self, kit: Kit, lease: Lease) -> None:
        self.kit = kit
        self.lease = lease
        self.job_id = lease.job_id
        self._prepared = False

    async def prepare(self) -> None:
        """Before the first step: use the current prompts, and bring to an end what a worker that
        stopped has left behind."""
        if not self._prepared:
            await self.kit.prompts.refresh()
            await self.kit.budget.recover(self.job_id)
            await self.kit.actions.reconcile(self.job_id)
            self._prepared = True

    @asynccontextmanager
    async def write(self) -> AsyncGenerator[tuple[AsyncSession, JobRow]]:
        async with self.kit.leases.write(self.lease) as (session, job):
            yield session, job

    async def read(self) -> JobRow:
        async with self.write() as (_, job):
            return job

    async def say(self, text: str) -> None:
        """What people see the job doing: an outcome in progress, never "thinking"."""
        async with self.write() as (_, job):
            if job.activity == text:
                return
            job.activity = text
            job.updated_at = self.kit.clock.now()
        await self.kit.events.live(self.job_id, "activity", {"activity": text})

    def speaker(self, strand_id: str) -> Callable[[str], Awaitable[None]]:
        """`say` for an assistant, which is shown next to the lead and not in its place."""

        async def say(text: str) -> None:
            async with self.write() as (session, _):
                strand = await session.get(StrandRow, strand_id)
                if strand is not None:
                    strand.activity = text
            data = {"activity": text, "strand_id": strand_id}
            await self.kit.events.live(self.job_id, "activity", data)

        return say

    async def model(self, ref: str) -> ModelInfo:
        try:
            info = await self.kit.catalogue.get(ref)
        except NotFound as error:
            raise ModelUnfit(f"The model {ref} is no longer offered here.") from error
        if not info.enabled:
            raise ModelUnfit(f"{info.name} has been switched off.")
        return info

    async def window(self) -> int:
        """How many tokens the model of the job reads at once."""
        info = await self.model((await self.read()).model)
        return info.context_tokens or UNKNOWN_WINDOW

    async def enter(self, session: AsyncSession, job: JobRow, phase: Phase) -> None:
        if job.phase != phase:
            job.phase = phase
            job.updated_at = self.kit.clock.now()
            await self.kit.events.append(session, job.id, "job.phase", {"phase": phase})
