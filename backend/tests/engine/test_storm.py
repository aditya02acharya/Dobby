"""Everything goes wrong at once: workers are killed, the database goes away and comes back.

The other tests hit one chosen moment. This one hits whatever is going on, in several jobs at a
time, and looks only at what must hold in the end.
"""

import asyncio
import random
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import psycopg
import pytest
from mock_gateway.request import ModelRequest
from psycopg import sql
from sqlalchemy.engine import make_url

from dobby.contract import FINAL_STATUSES, ActionDecision, ActionStatus, JobStatus
from dobby.core.clock import SystemClock
from dobby.core.config import Settings
from dobby.store.tables import OutcomeRow
from tests.support.smtp import MailServer

from .harness import Engine
from .script import Reply, Script, submits, use, writes
from .test_crashes import Victim
from .test_whole_jobs import GOOD, substantial

_JOBS = 5
_KILLS = 8


@pytest.fixture
def clock() -> SystemClock:
    return SystemClock()


class Workers:
    """Two of them. A killed one is replaced, as Docker does it."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._workers = [Victim(settings), Victim(settings)]

    def kill(self) -> None:
        number = random.randrange(len(self._workers))
        self._workers[number].die()
        self._workers[number] = Victim(self._settings)

    def end(self) -> None:
        for worker in self._workers:
            worker.die()


@asynccontextmanager
async def database_away(settings: Settings) -> AsyncGenerator[None]:
    """No connection to it survives and none can be made, as during a restart of the server."""
    url = make_url(settings.database_url.get_secret_value())
    server = url.set(database="postgres").render_as_string(hide_password=False)
    name = sql.Identifier(url.database or "")
    allow = sql.SQL("ALTER DATABASE {} ALLOW_CONNECTIONS {}")
    async with await psycopg.AsyncConnection.connect(server, autocommit=True) as connection:
        await connection.execute(allow.format(name, sql.SQL("false")))
        try:
            await connection.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s",
                [url.database],
            )
            yield
        finally:
            await connection.execute(allow.format(name, sql.SQL("true")))


async def test_a_worker_lives_through_a_restart_of_the_database(
    engine: Engine, script: Script, settings: Settings
) -> None:
    """In the middle of a step, for longer than the model takes to answer. No other worker is there
    to take over, so the same one has to pick the job up again."""
    asked = asyncio.Event()

    def work(request):
        asked.set()
        if not request.results("write_deliverable"):
            return writes(request, GOOD).delivered(seconds=1.5)
        return submits(request)

    script.work = work
    worker = Victim(settings)
    try:
        job_id = await engine.add_job()

        async def in_the_middle() -> bool:
            return asked.is_set()

        await engine.until(in_the_middle)
        async with database_away(settings):
            await asyncio.sleep(4)
        outcome = await engine.until_done(job_id)
        assert not worker.is_dead
    finally:
        worker.die()
    assert outcome.status == JobStatus.COMPLETE, outcome.gaps
    (deliverable,) = await engine.services.deliverables.of_job(job_id)
    assert deliverable.current_version == 1
    assert (await engine.services.budget.summary(job_id)).reserved_usd == 0


async def test_a_short_restart_of_the_database_costs_no_answer(
    engine: Engine, script: Script, settings: Settings
) -> None:
    """What a model is still writing is paid for. It was thrown away and asked for again, because
    the look for new instructions failed for a moment."""
    asked = asyncio.Event()

    def work(request):
        if request.results("write_deliverable"):
            return submits(request)
        asked.set()
        return writes(request, GOOD).delivered(seconds=6)

    script.work = work
    worker = Victim(settings)
    try:
        job_id = await engine.add_job()

        async def in_the_middle() -> bool:
            return asked.is_set()

        await engine.until(in_the_middle)
        async with database_away(settings):
            await asyncio.sleep(1.2)
        outcome = await engine.until_done(job_id)
    finally:
        worker.die()
    assert outcome.status == JobStatus.COMPLETE, outcome.gaps
    first = [each for each in script.work_requests if not each.results("write_deliverable")]
    assert len(first) == 1


def reports_by_email(request: ModelRequest) -> Reply:
    subject = next(f"Report {n}" for n in range(_JOBS) if f"number {n}?" in str(request.messages))
    if not request.results("write_deliverable"):
        return writes(request, GOOD, "Bus report.md").delivered(seconds=0.5)
    if not request.results("propose_email"):
        to = ["ann@example.com"]
        return use(request, "propose_email", to=to, subject=subject, body="104")
    return submits(request).delivered(seconds=0.5)


async def approve_everything(engine: Engine, job_id: str) -> None:
    for action in await engine.services.actions.of_job(job_id):
        if action.status == ActionStatus.PROPOSED:
            yes = ActionDecision(approve=True, fingerprint=action.fingerprint)
            await engine.services.actions.decide(action.id, yes, engine.owner)


async def is_over(engine: Engine, job_id: str) -> bool:
    """Ended, with nothing held any more: no lease and no money."""
    job = await engine.job(job_id)
    if job.status not in FINAL_STATUSES or job.lease_owner:
        return False
    return not (await engine.services.budget.summary(job_id)).reserved_usd


async def test_every_job_ends_truthfully_and_nothing_is_sent_twice(
    engine: Engine, script: Script, settings: Settings, mail: MailServer
) -> None:
    script.triage, script.work = substantial(), reports_by_email
    workers = Workers(settings)

    class Dangerous(list):
        """The moment at which nobody knows whether an email was sent."""

        def append(self, data: bytes) -> None:
            super().append(data)
            if random.random() < 0.5:
                workers.kill()

    mail.raw = Dangerous()
    try:
        jobs = [await engine.add_job(f"What about number {n}?") for n in range(_JOBS)]
        for kill in range(_KILLS):
            for job_id in jobs:
                await approve_everything(engine, job_id)
            await asyncio.sleep(random.uniform(0.5, 4))
            workers.kill()
            if kill == _KILLS // 2:
                async with database_away(settings):
                    await asyncio.sleep(4)
        for job_id in jobs:

            async def ends(job_id: str = job_id) -> bool:
                await approve_everything(engine, job_id)
                return await is_over(engine, job_id)

            await engine.until(ends, "the job to end")
    finally:
        workers.end()

    sent = [str(message["Subject"]) for message in mail.messages]
    for number, job_id in enumerate(jobs):
        await tells_the_truth(engine, job_id, sent.count(f"Report {number}"))


async def tells_the_truth(engine: Engine, job_id: str, times_sent: int) -> None:
    (action,) = await engine.services.actions.of_job(job_id)
    (outcome,) = await engine.rows(OutcomeRow, job_id)
    (deliverable,) = await engine.services.deliverables.of_job(job_id)
    assert deliverable.current_version == 1
    if action.status == ActionStatus.CONFIRMED:
        assert times_sent == 1
        assert outcome.status == JobStatus.COMPLETE, outcome.gaps
        return
    # It is said that nobody knows, and it is not done again.
    assert action.status == ActionStatus.UNKNOWN
    assert times_sent <= 1
    assert outcome.status == JobStatus.PARTIAL
    assert "Nobody knows whether this happened" in str(outcome.gaps)
