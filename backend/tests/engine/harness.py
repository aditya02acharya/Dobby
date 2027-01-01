"""Running jobs in a test and waiting for what becomes of them."""

import asyncio
import json
import os
import subprocess
import sys
from collections.abc import Awaitable, Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import mock_gateway
from sqlalchemy import select

from dobby.checks import Checks, Gate
from dobby.checks.context import Bench
from dobby.checks.digest import Digests
from dobby.checks.kinds import every_file, reviews
from dobby.checks.registry import Checker, Registry
from dobby.contract import (
    FINAL_STATUSES,
    Command,
    CommandCreate,
    CommandKind,
    JobStatus,
    Outcome,
    Person,
    TraceEvent,
)
from dobby.core.config import Settings
from dobby.engine.assembly import build_kit
from dobby.engine.supervisor import Supervisor
from dobby.jobs.answering import Answers
from dobby.jobs.brief import Briefs
from dobby.jobs.commands import Commands
from dobby.jobs.models import ModelChoices
from dobby.jobs.terms import Terms
from dobby.services import Services
from dobby.store.tables import JobRow, OutcomeRow, QuestionRow, ToolCallRow
from tests.support.clock import FakeClock
from tests.support.rows import job_row

from .script import Script

MODEL = "mock/engine"
_BACKEND = Path(__file__).parents[2]
_PATIENCE = 120.0  # real seconds, for a machine that is busy with other things


def with_few_checks(s: Services, *more: Checker) -> Services:
    """Only checks that need no sandbox and that a script can foresee, and those of a test."""
    registry = Registry(
        (
            reviews.RequestAnswered(),
            reviews.RequirementMet(),
            every_file.FileOpens(),
            every_file.NothingUnfinished(),
            *more,
        )
    )
    bench = Bench(
        database=s.database,
        blobs=s.blobs,
        changes=s.changes,
        looks=s.looks,
        clock=s.clock,
        conflicts=s.conflicts,
        deliverables=s.deliverables,
        evidences=s.evidences,
        fetcher=s.fetcher,
        models=s.model_client,
        prompts=s.prompts,
        sandbox=s.sandbox,
    )
    gate = Gate(s.database, s.events, s.preferences, registry, s.clock, s.blobs)
    checks = Checks(s.database, s.events, s.preferences, registry, gate, bench)
    choices = ModelChoices(s.models)
    commands = Commands(s.database, s.events, s.clock, s.materials, s.rounds, s.actions, checks)
    return replace(
        s,
        gate=gate,
        checks=checks,
        briefs=Briefs(s.database, s.events, s.clock, checks, s.materials, gate),
        commands=commands,
        digests=Digests(gate, s.model_client, s.prompts, s.preferences, s.blobs, s.clock),
        answers=Answers(
            s.database, s.events, s.clock, checks, gate, commands, s.rounds, s.materials
        ),
        terms=Terms(
            s.database, s.events, s.clock, s.preferences, s.policy, s.actions, checks, choices
        ),
    )


def python_program(
    module: str,
    settings: Settings,
    *arguments: str,
    capture: bool = False,
    extra: dict[str, str] | None = None,
) -> subprocess.Popen[str]:
    """A Dobby program in a process of its own, with these settings in its environment."""
    values = settings.model_dump(mode="json", exclude_none=True)
    environment = {
        f"DOBBY_{name.upper()}": value if isinstance(value, str) else json.dumps(value)
        for name, value in values.items()
    }
    for name in ("database_url", "sandbox_token"):
        environment[f"DOBBY_{name.upper()}"] = getattr(settings, name).get_secret_value()
    folders = [_BACKEND, Path(mock_gateway.__file__).parents[1]]
    return subprocess.Popen(
        [sys.executable, "-m", module, *arguments],
        cwd=_BACKEND,
        env=os.environ
        | environment
        | (extra or {})
        | {"PYTHONPATH": os.pathsep.join(map(str, folders))},
        stderr=subprocess.PIPE if capture else None,
        text=True,
    )


class Engine:
    def __init__(
        self, services: Services, clock: FakeClock, script: Script, owner: Person, gateway_id: str
    ) -> None:
        self.services = services
        self.owner = owner
        self.gateway_id = gateway_id
        self.clock = clock
        self.script = script
        self.supervisors: list[tuple[Supervisor, asyncio.Task[None]]] = []

    def start(self, *, lease_seconds: float = 45, grace: float = 2) -> Supervisor:
        """Another worker, in this process."""
        kit = build_kit(self.services, lease_seconds=lease_seconds)
        supervisor = Supervisor(kit, look_every=0.05, grace=grace)
        self.supervisors.append((supervisor, asyncio.create_task(supervisor.run())))
        return supervisor

    async def stop(self) -> None:
        for supervisor, _ in self.supervisors:
            supervisor.stop()
        for _, task in self.supervisors:
            await task
        self.supervisors.clear()

    async def add_job(self, request: str = "How many buses are electric?", **changes: Any) -> str:
        values = {
            "model": f"{self.gateway_id}/{MODEL}",
            "requested_by": self.owner.name,
            "requested_by_id": self.owner.id,
            "clock_since": self.clock.now(),
            "created_at": self.clock.now(),
            "updated_at": self.clock.now(),
        }
        job = job_row(title=request[:60], request=request, **values | changes)
        async with self.services.database.session() as session:
            session.add(job)
            await self.services.events.append(session, job.id, "job.created", {}, "Owner")
        return job.id

    async def job(self, job_id: str) -> JobRow:
        async with self.services.database.session() as session:
            return await session.get_one(JobRow, job_id)

    async def rows(self, table: Any, job_id: str) -> list[Any]:
        async with self.services.database.session() as session:
            return list(await session.scalars(select(table).where(table.job_id == job_id)))

    async def events(self, job_id: str, *types: str) -> list[TraceEvent]:
        found = await self.services.events.read(0, job_id=job_id)
        return [event for event in found if not types or event.type in types]

    async def questions(self, job_id: str) -> list[QuestionRow]:
        return await self.rows(QuestionRow, job_id)

    async def tell(self, job_id: str, kind: CommandKind, text: str = "", **more: Any) -> Command:
        wanted = CommandCreate(kind=kind, text=text, **more)
        return await self.services.commands.send(job_id, wanted, self.owner)

    async def until(self, condition: Callable[[], Awaitable[Any]], what: str = "it") -> Any:
        try:
            async with asyncio.timeout(_PATIENCE):
                while not (found := await condition()):
                    if self.script.error:
                        raise self.script.error
                    await asyncio.sleep(0.02)
                return found
        except TimeoutError as error:
            raise AssertionError(f"Waited in vain for {what}") from error

    async def until_status(self, job_id: str, *statuses: JobStatus) -> JobRow:
        async def reached() -> JobRow | None:
            job = await self.job(job_id)
            return job if job.status in statuses else None

        try:
            return await self.until(reached)
        except AssertionError as error:
            job = await self.job(job_id)
            calls = await self.rows(ToolCallRow, job_id)
            trace = [(each.tool, each.result[:300]) for each in calls[-6:]]
            raise AssertionError(
                f"Waited for {statuses}, but the job is {job.status} in {job.phase} at step "
                f"{job.step}: {job.activity!r}. {trace}"
            ) from error

    async def until_done(self, job_id: str) -> Outcome:
        await self.until_status(job_id, *FINAL_STATUSES)
        return await self.outcome(job_id)

    async def outcome(self, job_id: str) -> Outcome:
        async with self.services.database.session() as session:
            row = await session.scalar(
                select(OutcomeRow)
                .where(OutcomeRow.job_id == job_id)
                .order_by(OutcomeRow.round.desc())
                .limit(1)
            )
        return Outcome.model_validate(row)

    async def text(self, job_id: str, filename: str = "answer.md") -> str:
        for each in await self.services.deliverables.of_job(job_id):
            if each.filename == filename:
                return await self.services.deliverables.text(job_id, each.id)
        raise AssertionError(f"There is no {filename}")
