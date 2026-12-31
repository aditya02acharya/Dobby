"""A worker is killed without warning, and the next one finishes the job correctly."""

from collections.abc import Generator

import pytest
from starlette.responses import HTMLResponse

from dobby.contract import (
    ActionDecision,
    ActionStatus,
    CommandKind,
    JobStatus,
    MaterialUse,
    Phase,
    StrandRole,
)
from dobby.core.clock import SystemClock
from dobby.core.config import Settings
from dobby.store.tables import (
    JobFileRow,
    MaterialPartRow,
    OutcomeRow,
    SourceRow,
    StrandRow,
    StrandStatus,
    ToolCallRow,
)
from tests.support.smtp import MailServer
from tests.support.web import Site

from .harness import Engine, python_program
from .script import Script, answer, is_met, submits, use, writes
from .test_material import add_job, counts_what_was_shown, handed, reads_once
from .test_whole_jobs import GOOD, substantial, writes_then_submits


@pytest.fixture
def clock() -> SystemClock:
    """Two processes can share nothing else."""
    return SystemClock()


class Victim:
    """`die` is called from inside the thing that the worker waits for."""

    def __init__(self, settings: Settings, at: str = "") -> None:
        """`at` is a moment at which it kills itself: see `worker_process`."""
        extra = {"DOBBY_TEST_DIE": at} if at else {}
        self._process = python_program("tests.engine.worker_process", settings, extra=extra)
        self.deaths = 0

    @property
    def is_dead(self) -> bool:
        return self._process.poll() is not None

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


async def test_killed_while_it_reads_the_request(
    engine: Engine, script: Script, victim: Victim
) -> None:
    script.triage = substantial()
    script.work = writes_then_submits(filename="Bus report.md")
    respond = script._respond

    def dies_first(request):
        victim.die()
        return respond(request)

    script._respond = dies_first
    job_id = await engine.add_job()
    await rescue(engine, victim)
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    assert len(await engine.services.deliverables.of_job(job_id)) == 1


async def test_killed_while_it_reads_the_second_file_of_rules(
    engine: Engine, script: Script, victim: Victim
) -> None:
    """The first is not paid for again."""
    script.triage = substantial()
    script.work = writes_then_submits(filename="Bus report.md")
    asked = list[str]()

    def respond(request):
        asked.append("one" if "Rule one." in request.last_user else "two")
        if asked == ["one", "two"]:
            victim.die()
        return answer(request, rules=[{"text": "A rule", "quote": f"Rule {asked[-1]}."}])

    script.rules = respond
    files = [
        await handed(engine, f"{name}.txt", f"Rule {name}.", use=MaterialUse.FOLLOW)
        for name in ("one", "two")
    ]
    job_id = await add_job(engine, "How many buses are electric?", *files)
    await rescue(engine, victim)
    await engine.until_done(job_id)
    assert asked == ["one", "two", "two"]
    rows = await engine.rows(JobFileRow, job_id)
    assert sorted(row.rules[0]["quote"] for row in rows) == ["Rule one.", "Rule two."]
    assert len(await engine.rows(MaterialPartRow, job_id)) == 2


async def test_killed_while_an_assistant_works(
    engine: Engine, script: Script, victim: Victim
) -> None:
    """Whoever takes over has one lead and one assistant, and gets one report."""

    def work(request):
        if not (reports := request.results("delegate")):
            assignment = {"title": "Depots", "task": "Find the depots."}
            return use(request, "delegate", assignments=[assignment])
        assert reports[0].text.count("16 at Harrow Lane") == 1
        return writes_then_submits()(request)

    def assistant(request):
        victim.die()
        return use(request, "submit", report="16 at Harrow Lane")

    script.work, script.assistant = work, assistant
    job_id = await engine.add_job()
    await rescue(engine, victim)
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    strands = await engine.rows(StrandRow, job_id)
    assert sorted((each.role, each.status) for each in strands) == [
        (StrandRole.ASSISTANT, StrandStatus.DONE),
        (StrandRole.LEAD, StrandStatus.DONE),
    ]
    assert (await engine.services.budget.summary(job_id)).reserved_usd == 0


async def test_killed_before_it_opens_a_file(
    engine: Engine, script: Script, settings: Settings
) -> None:
    """The next worker does not know how much the model was asked with, and still counts only what
    will be shown of the file."""
    lines = "\n".join(f"{n}. Route {n} has {n} stops and runs until ten." for n in range(1, 151))
    script.triage, script.work = substantial(), reads_once
    file = await handed(engine, "routes.txt", lines)
    victim = Victim(settings, at="read_file")
    try:
        model = f"{engine.gateway_id}/mock/8k"
        job_id = await add_job(engine, "Summarise A.", file, model=model)

        async def dead() -> bool:
            return victim.is_dead

        await engine.until(dead, "the worker to kill itself")
    finally:
        victim.die()
    engine.start()
    await engine.until_done(job_id)
    await counts_what_was_shown(engine, script, job_id, 150)


async def test_killed_while_it_repairs(engine: Engine, script: Script, victim: Victim) -> None:
    """The failures were told once. Whoever takes over repairs once and is checked once more."""
    script.triage = substantial()

    def work(request):
        if "Checks found problems" in request.last_user:
            victim.die()
            return writes(request, GOOD, "Bus report.md")
        if request.results("write_deliverable"):
            return submits(request)
        return writes(request, f"{GOOD} TODO: say where.", "Bus report.md")

    script.work = work
    job_id = await engine.add_job()
    await rescue(engine, victim)
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, outcome
    job = await engine.job(job_id)
    assert job.repairs == 1
    (deliverable,) = await engine.services.deliverables.of_job(job_id)
    assert deliverable.current_version == 2
    told = [m.text for m in script.work_requests[-1].messages if m.role == "user"]
    assert sum("Checks found problems" in text for text in told) == 1


@pytest.mark.parametrize("moment", ["before_gate", "after_gate"])
async def test_killed_while_it_finishes(
    engine: Engine, script: Script, settings: Settings, mail: MailServer, moment: str
) -> None:
    """Around the decision that ends the job. It is decided once, the proposal that nobody
    decided is closed, and nothing is sent."""

    def work(request):
        if not request.results("write_deliverable"):
            return writes(request, GOOD)
        if not request.results("propose_email"):
            return use(
                request, "propose_email", to=["ann@example.com"], subject="Buses", body="104"
            )
        return submits(request)

    script.work = work
    victim = Victim(settings, at=moment)
    try:
        job_id = await engine.add_job()
        await engine.until_status(job_id, JobStatus.WAITING)
        await engine.tell(job_id, CommandKind.FINISH)

        async def dead() -> bool:
            return victim.is_dead

        await engine.until(dead, "the worker to kill itself")
    finally:
        victim.die()
    engine.start()
    outcome = await engine.until_done(job_id)
    assert outcome.status in (JobStatus.COMPLETE, JobStatus.PARTIAL)
    assert len(await engine.rows(OutcomeRow, job_id)) == 1

    async def closed() -> bool:
        (action,) = await engine.services.actions.of_job(job_id)
        return action.status == ActionStatus.VOIDED

    await engine.until(closed, "the open proposal to be closed")

    async def given_back() -> bool:
        return (await engine.job(job_id)).lease_owner is None

    await engine.until(given_back, "the dead worker's lease to be dropped")
    assert (await engine.job(job_id)).phase == Phase.DONE
    assert mail.raw == []
