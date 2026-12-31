"""Which words are in use, and putting other ones in use.

The files that ship are the baseline and always remain available. Versions in the database, made by
the optimiser or a person, take their place while they are active: for one model, or for all.
"""

import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select

from dobby.contract import PromptVersion
from dobby.core.clock import Clock
from dobby.core.errors import Conflict, NotFound
from dobby.store.events import EventLog
from dobby.store.session import Database
from dobby.store.tables import JobRow, PromptVersionRow

from .files import PromptFile, shipped
from .template import BadPrompt, fill

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RenderedPrompt:
    name: str
    version: str
    text: str  # the system message, or the whole text when there is no `user`
    user: str = ""  # the message with the material of this call

    def messages(self) -> list[dict[str, Any]]:
        """The user message as `ModelCall.messages`. Use it together with `system=prompt.text`."""
        return [{"role": "user", "content": self.user}]


def render(prompt: PromptFile, inputs: Mapping[str, str]) -> RenderedPrompt:
    """Every declared input must be given, `""` when there is nothing to say, and no other."""
    if wrong := prompt.inputs ^ set(inputs):
        missing, extra = sorted(prompt.inputs - set(inputs)), sorted(wrong - prompt.inputs)
        parts = [f"missing: {', '.join(missing)}"] if missing else []
        parts += [f"unknown: {', '.join(extra)}"] if extra else []
        raise BadPrompt(f"Wrong inputs for the prompt {prompt.name} ({'; '.join(parts)}).")
    text, user = fill(prompt.system, inputs), fill(prompt.user, inputs)
    return RenderedPrompt(prompt.name, prompt.version, text, user)


class Prompts:
    """`render` reads a cache, because it runs on every step. `refresh` fills the cache.

    The worker refreshes when it claims a job, so an activated version is in use from the next job
    on. Jobs that run beside it take it up as well, and `record` notes it.
    """

    def __init__(self, database: Database, events: EventLog, clock: Clock) -> None:
        self._database = database
        self._events = events
        self._clock = clock
        self._active: dict[tuple[str, str], PromptFile] = {}

    def current(self, name: str, *, model: str = "") -> PromptFile:
        if name not in shipped():
            raise BadPrompt(f"There is no prompt named {name}.")
        return self._active.get((name, model)) or self._active.get((name, "")) or shipped()[name]

    def render(self, name: str, *, model: str = "", **inputs: str) -> RenderedPrompt:
        return render(self.current(name, model=model), inputs)

    async def refresh(self) -> None:
        async with self._database.session() as session:
            rows = (
                await session.scalars(select(PromptVersionRow).where(PromptVersionRow.active))
            ).all()
        self._active = _in_use(rows)

    async def record(self, job_id: str, *used: RenderedPrompt) -> None:
        """Note on the job which versions it used. Writes only when something is new."""
        versions = {prompt.name: prompt.version for prompt in used}
        known = select(JobRow.prompt_versions).where(JobRow.id == job_id)
        async with self._database.session() as session:
            if versions.items() <= (await session.scalar(known) or {}).items():
                return  # without waiting for whoever is writing to the job
            job = await session.get(JobRow, job_id, with_for_update=True)
            if job is not None:
                job.prompt_versions = job.prompt_versions | versions

    async def versions(self) -> list[PromptVersion]:
        """Every prompt with every version that can be activated, the shipped one first."""
        async with self._database.session() as session:
            query = select(PromptVersionRow).order_by(PromptVersionRow.created_at)
            rows = (await session.scalars(query)).all()
        in_use = _in_use(row for row in rows if row.active)
        found = []
        for name, prompt in shipped().items():
            found.append(
                PromptVersion(
                    name=name,
                    version=prompt.version,
                    active=(name, "") not in in_use,
                    origin="shipped",
                    text=prompt.body,
                    note=prompt.purpose,
                    created_at=self._clock.now(),
                )
            )
            for row in rows:
                if row.name == name:
                    active = row.active and (name, row.model) in in_use
                    stored = PromptVersion.model_validate(row)
                    found.append(stored.model_copy(update={"active": active}))
        return found

    async def save(self, version: PromptVersion) -> PromptVersion:
        """Store another version, not yet in use."""
        _usable(version)
        values = version.model_dump(exclude={"active", "created_at"})
        async with self._database.session() as session:
            taken = select(PromptVersionRow.id).where(
                PromptVersionRow.name == version.name,
                PromptVersionRow.version == version.version,
                PromptVersionRow.model == version.model,
            )
            if version.version == shipped()[version.name].version or await session.scalar(taken):
                raise Conflict(f"{version.name} already has a version {version.version}.")
            row = PromptVersionRow(**values, created_at=self._clock.now())
            session.add(row)
            await session.flush()
            return PromptVersion.model_validate(row)

    async def activate(self, name: str, version: str, *, model: str = "", by: str) -> None:
        """Put a version in use. Naming the shipped version is how to go back."""
        if name not in shipped():
            raise NotFound(f"There is no prompt named {name}.")
        async with self._database.session() as session:
            # Locked in the same order by everybody, so that two people cannot activate one each.
            rows = (
                await session.scalars(
                    select(PromptVersionRow)
                    .where(PromptVersionRow.name == name, PromptVersionRow.model == model)
                    .order_by(PromptVersionRow.id)
                    .with_for_update()
                )
            ).all()
            wanted = next((row for row in rows if row.version == version), None)
            if wanted is None and version != shipped()[name].version:
                raise NotFound(f"{name} has no version {version} for this model.")
            if wanted is not None:
                _usable(wanted)
            for row in rows:
                row.active = False
            await session.flush()  # before the next one, because only one may be active
            if wanted is not None:
                wanted.active = True
            data = {"name": name, "version": version, "model": model}
            await self._events.append(session, None, "prompt.changed", data, by)
        await self.refresh()


def _in_use(active: Iterable[PromptVersionRow]) -> dict[tuple[str, str], PromptFile]:
    """By name and model. A release may change what a prompt needs, and older words would then fail
    every job, so they are left out."""
    found = {}
    for row in active:
        try:
            found[row.name, row.model] = _usable(row)
        except BadPrompt as problem:
            logger.warning("Using the shipped %s instead of %s: %s", row.name, row.id, problem)
    return found


def _usable(version: PromptVersionRow | PromptVersion) -> PromptFile:
    """The stored words, provided that they still fit the inputs callers give."""
    if version.name not in shipped():
        raise BadPrompt(f"There is no prompt named {version.name}.")
    return shipped()[version.name].with_body(version.text, version.version)
