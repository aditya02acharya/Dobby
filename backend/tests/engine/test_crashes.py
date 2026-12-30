"""A worker is killed without warning, and the next one finishes the job correctly."""

from collections.abc import Generator

import pytest
from starlette.responses import HTMLResponse

from dobby.contract import ActionDecision, ActionStatus, JobStatus
from dobby.core.clock import SystemClock
from dobby.core.config import Settings
from dobby.store.tables import SourceRow, ToolCallRow
from tests.support.smtp import MailServer
from tests.support.web import Site

from .harness import Engine, python_program
from .script import Script, is_met, use
from .test_whole_jobs import GOOD, writes_then_submits


@pytest.fixture
def clock() -> SystemClock:
    """Two processes can share nothing else."""
    return SystemClock()


class Victim:
    """`die` is called from inside the thing that the worker waits for."""

    def __init__(self, settings: Settings) -> None:
        self._process = python_program("tests.engine.worker_process", settings)
        self.deaths = 0

    def die(self) -> None:
        if self._process.poll() is None:
            self._process.kill()
            self._process.wait()
            self.deaths += 1


@pytest.fixture
def victim(settings: Settings, engine: Engine) -> Generator[Victim]:
    victim = Victim(settings)
    yield victim
    victim.die()


async def rescue(engine: Engine, victim: Victim) -> None:
    async def dead() -> bool:
        return victim.deaths == 1

    await engine.until(dead, "the worker to be killed")
    engine.start()


async def test_killed_in_the_middle_of_a_model_call(
    engine: Engine, script: Script, victim: Victim
) -> None:
    def work(request):
        victim.die()
        return writes_then_submits()(request)

    script.work = work
    job_id = await engine.add_job()
    await rescue(engine, victim)
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, outcome
    job = await engine.job(job_id)
    assert job.epoch > 1
    assert (await engine.services.budget.summary(job_id)).reserved_usd == 0


async def test_killed_while_it_reads_a_page(
    engine: Engine, script: Script, victim: Victim, site: Site, settings: Settings
) -> None:
    """Reading has no effect outside, so it is simply done again and the agent never notices."""

    def page(_):
        victim.die()
        return HTMLResponse(f"<title>Buses</title><p>{GOOD} {GOOD}</p>")

    site.pages["/buses"] = page

    def work(request):
        if not request.results("open_page"):
            return use(request, "open_page", url=f"{site.url}/buses")
        assert "104 electric buses" in request.results("open_page")[0].text
        return writes_then_submits()(request)

    script.work = work
    job_id = await engine.add_job()
    await rescue(engine, victim)
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    calls = await engine.rows(ToolCallRow, job_id)
    assert [call.tool for call in calls] == ["open_page", "write_deliverable", "submit"]
    assert len(await engine.rows(SourceRow, job_id)) == 1


async def test_killed_in_the_middle_of_an_effect(
    engine: Engine, script: Script, victim: Victim, mail: MailServer
) -> None:
    """The email was accepted, and the worker died before it could note that. Nobody knows, so
    nobody sends it again, and the person is told."""

    class LastWords(list):
        def append(self, data) -> None:
            super().append(data)
            victim.die()

    mail.raw = LastWords()

    def work(request):
        if not request.results("propose_email"):
            return use(
                request, "propose_email", to=["ann@example.com"], subject="Buses", body="104"
            )
        return writes_then_submits()(request)

    script.work = work
    job_id = await engine.add_job()
    await engine.until_status(job_id, JobStatus.WAITING)
    (action,) = await engine.services.actions.of_job(job_id)
    yes = ActionDecision(approve=True, fingerprint=action.fingerprint)
    await engine.services.actions.decide(action.id, yes, engine.owner)
    await rescue(engine, victim)
    outcome = await engine.until_done(job_id)
    (action,) = await engine.services.actions.of_job(job_id)
    assert action.status == ActionStatus.UNKNOWN
    assert len(mail.raw) == 1
    assert outcome.status == JobStatus.PARTIAL
    assert "Nobody knows whether" in str(script.work_requests[-1].messages)


async def test_killed_while_checking(engine: Engine, script: Script, victim: Victim) -> None:
    script.work = writes_then_submits()

    def review(request):
        victim.die()
        return is_met(request)

    script.review = review
    job_id = await engine.add_job()
    await rescue(engine, victim)
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    (deliverable,) = await engine.services.deliverables.of_job(job_id)
    assert deliverable.current_version == 1
