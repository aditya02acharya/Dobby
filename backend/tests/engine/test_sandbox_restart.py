"""The sandbox starts again in the middle of a program."""

import secrets
from collections.abc import Generator

import pytest

from dobby.contract import JobStatus
from tests.support import sandbox

from .harness import Engine
from .script import Script, submits, use, writes
from .test_whole_jobs import GOOD

pytestmark = pytest.mark.skipif(not sandbox.available(), reason="needs the sandbox image")

SLOW = """
import pathlib, time
pathlib.Path("half.txt").write_text("16")
time.sleep(600)
"""


@pytest.fixture
def container() -> str:
    return f"dobby-restart-test-{secrets.token_hex(4)}"


@pytest.fixture
def sandbox_address(container: str) -> Generator[tuple[str, str]]:
    with sandbox.running_sandbox(container) as address:
        yield address


async def test_the_agent_is_told_and_goes_on(
    engine: Engine, script: Script, container: str
) -> None:
    def work(request):
        runs = request.results("run_code")
        if not runs:
            return use(request, "run_code", code=SLOW, purpose="Counting for ever")
        assert "may have run in part" in runs[0].text, runs[0].text
        if len(runs) == 1:  # at once, while the sandbox may still be starting
            return use(request, "run_code", code="print('found', open('half.txt').read())")
        assert "found 16" in runs[1].text, runs[1].text
        if not request.results("write_deliverable"):
            return writes(request, GOOD)
        return submits(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job()

    async def half_done() -> bool:
        listed = await engine.services.sandbox.list(job_id) if await is_counting() else None
        return listed is not None and any(file.path == "half.txt" for file in listed.files)

    async def is_counting() -> bool:
        return (await engine.job(job_id)).activity == "Counting for ever"

    await engine.until(half_done, "the program to be in the middle of it")
    sandbox.restart(container)
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, outcome.gaps
