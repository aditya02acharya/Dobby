"""`python -m dobby.worker`, the way Compose runs it."""

import asyncio
import signal
from collections.abc import AsyncGenerator
from subprocess import Popen

import pytest

from dobby.contract import FINAL_STATUSES
from dobby.core.clock import SystemClock
from dobby.core.config import Settings

from .harness import Engine, python_program
from .script import Script, writes
from .test_whole_jobs import GOOD, writes_then_submits


@pytest.fixture
def clock() -> SystemClock:
    return SystemClock()


@pytest.fixture
async def worker(engine: Engine, settings: Settings) -> AsyncGenerator[Popen[str]]:
    process = python_program("dobby.worker", settings)
    yield process
    process.kill()
    process.wait()


async def ended(process: Popen[str], seconds: float) -> int:
    return await asyncio.wait_for(asyncio.to_thread(process.wait), seconds)


async def test_it_works_and_stops_when_told_to(
    engine: Engine, script: Script, settings: Settings, worker: Popen[str]
) -> None:
    script.work = writes_then_submits()
    job_id = await engine.add_job()
    await engine.until_status(job_id, *FINAL_STATUSES)
    assert await engine.text(job_id) == GOOD
    assert await ended(python_program("dobby.worker", settings, "health"), 30) == 0

    script.work = lambda request: writes(request, GOOD).delivered(seconds=60)
    asked = len(script.work_requests)
    second = await engine.add_job()

    async def in_the_middle() -> bool:
        return len(script.work_requests) > asked

    await engine.until(in_the_middle)
    worker.send_signal(signal.SIGTERM)
    assert await ended(worker, 18) == 0, "Compose kills it after 20 seconds"
    job = await engine.job(second)
    assert (job.lease_owner, job.clock) == (None, "waiting")
    assert (await engine.services.budget.summary(second)).reserved_usd == 0
    assert await ended(python_program("dobby.worker", settings, "health"), 30) == 1
