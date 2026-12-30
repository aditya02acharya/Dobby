"""Everything that can stand in the way, and what a person then sees."""

from datetime import timedelta
from decimal import Decimal

import pytest
from mock_gateway.errors import GatewayError
from mock_gateway.request import ToolCall

from dobby.contract import JobStatus, Limits
from dobby.store.tables import DecisionRow, JobRow, NoteKind, NoteRow, SourceRow
from tests.support.web import Site

from .harness import MODEL, Engine
from .script import Reply, Script, submits, use, writes
from .test_whole_jobs import GOOD, substantial, writes_then_submits


async def test_an_outage_is_waited_out(engine: Engine, script: Script) -> None:
    """The client has its own short patience; after that the job waits without holding a place."""

    def down(request):
        raise GatewayError(529, "Overloaded")

    script.work = down
    engine.start()
    job_id = await engine.add_job()

    async def waits_for_better_times() -> JobRow | None:
        job = await engine.job(job_id)
        return job if job.status == JobStatus.QUEUED and job.wake_at else None

    job = await engine.until(waits_for_better_times)
    assert "Trying again in" in job.activity
    assert job.failures == 1
    script.work = writes_then_submits()
    engine.clock.advance(60)
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    assert (await engine.job(job_id)).failures == 0


@pytest.mark.parametrize("model", ["mock/toolless", "mock/priceless", "mock/gone"])
async def test_a_model_that_cannot_do_it_needs_a_person(
    engine: Engine, script: Script, model: str
) -> None:
    script.work = writes_then_submits()
    engine.start()
    job_id = await engine.add_job(model=f"{engine.gateway_id}/{model}")
    job = await engine.until_status(job_id, JobStatus.WAITING)
    assert job.waiting_for == "model", job.activity
    other = f"{engine.gateway_id}/{MODEL}"
    await engine.services.terms.change_model(job_id, other, None, engine.owner)
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE


async def test_a_mistake_in_our_code_pauses_the_job_after_three_attempts(
    engine: Engine, script: Script, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(job_id: str) -> str:
        raise ZeroDivisionError

    monkeypatch.setattr(engine.services.recall, "advise", broken)
    engine.start()
    job_id = await engine.add_job()

    async def paused() -> bool:
        engine.clock.advance(30)
        return (await engine.job(job_id)).status == JobStatus.PAUSED

    await engine.until(paused)
    assert "3 times" in (await engine.job(job_id)).activity


async def test_a_broken_tool_does_not_end_the_job(
    engine: Engine, script: Script, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(*_, **__):
        raise ZeroDivisionError

    monkeypatch.setattr(engine.services.search, "search", broken)

    def work(request):
        if not request.results("search_web"):
            return use(request, "search_web", query="buses")
        return writes_then_submits()(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job()
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    assert "fault in Dobby" in str(script.work_requests[-1].messages)


async def test_wrong_arguments_and_unknown_tools_are_explained(
    engine: Engine, script: Script
) -> None:
    def work(request):
        if not request.results():
            calls = (ToolCall("make_coffee", "{}"), ToolCall("open_page", '{"address": 1}'))
            return Reply(calls=calls)
        return writes_then_submits()(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job()
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    first, second = script.work_requests[1].results()[:2]
    assert "There is no tool" in first.text
    assert "url" in second.text


async def test_the_deadline_delivers_what_there_is(engine: Engine, script: Script) -> None:
    script.triage = substantial()

    def work(request):
        if not request.results("write_deliverable"):
            return writes(request, GOOD, "Bus report.md")
        engine.clock.advance(1_200)
        return use(request, "take_note", text=f"Note {len(request.results('take_note'))}")

    script.work = work
    deadline = engine.clock.now() + timedelta(hours=1)
    job_id = await engine.add_job(limits={"deadline_at": deadline.isoformat()})
    engine.start()
    await engine.until_done(job_id)
    notices = [each.data["text"] for each in await engine.events(job_id, "notice")]
    assert notices[-1].startswith("The deadline has passed.")
    decisions = [each.text for each in await engine.rows(DecisionRow, job_id)]
    assert any("deadline has passed" in text for text in decisions)
    assert await engine.text(job_id, "Bus report.md") == GOOD


async def test_used_up_working_time_asks(engine: Engine, script: Script) -> None:
    script.triage = substantial()

    def work(request):
        engine.clock.advance(600)
        return use(request, "take_note", text=f"Note {len(request.results('take_note'))}")

    script.work = work
    job_id = await engine.add_job(limits={"working_minutes": 25})
    engine.start()
    job = await engine.until_status(job_id, JobStatus.WAITING)
    assert (job.waiting_for, job.clock) == ("limit", "waiting")
    assert job.working_seconds >= 25 * 60
    script.work = writes_then_submits(filename="Bus report.md")
    more = Limits(working_minutes=90)
    await engine.services.terms.change_limits(job_id, more, engine.owner)
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE


async def test_a_deadline_ends_the_wait_for_an_answer(engine: Engine, script: Script) -> None:
    script.work = lambda request: (
        submits(request)
        if request.results("ask_person")
        else use(request, "ask_person", question="Which one?", why="It matters", blocking=True)
    )
    deadline = engine.clock.now() + timedelta(hours=1)
    job_id = await engine.add_job(limits={"deadline_at": deadline.isoformat()})
    engine.start()
    await engine.until_status(job_id, JobStatus.WAITING)
    engine.clock.advance(3_601)
    outcome = await engine.until_done(job_id)
    assert outcome.status in (JobStatus.PARTIAL, JobStatus.BLOCKED)


async def test_a_long_job_in_a_small_window(engine: Engine, script: Script, site: Site) -> None:
    """The gateway refuses a request that does not fit, so every one of these did."""
    script.triage = substantial()
    article = "<p>The depot at Harrow Lane holds 16 buses that wait for parts.</p>" * 120
    for number in range(12):
        site.html(f"/{number}", f"<title>Depot {number}</title>{article}")

    def work(request):
        number = len(script.work_requests) - 1
        if number < 12:
            return use(request, "open_page", url=f"{site.url}/{number}")
        if number == 12:
            return writes(request, GOOD, "Bus report.md")
        return submits(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job(model=f"{engine.gateway_id}/mock/8k")
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    assert (await engine.job(job_id)).failures == 0
    assert len(await engine.rows(SourceRow, job_id)) == 12
    for request in script.work_requests:
        assert "State how many buses are electric" in request.messages[-1].text
    decisions = [each.text for each in await engine.rows(DecisionRow, job_id)]
    assert sum("reads too little at once" in text for text in decisions) == 1
    summaries = [n for n in await engine.rows(NoteRow, job_id) if n.kind == NoteKind.SUMMARY]
    assert len(summaries) in (1, 2), "each of them costs money"


async def test_no_call_costs_more_than_is_left(engine: Engine, script: Script) -> None:
    script.triage = substantial()
    script.work = lambda request: use(
        request, "take_note", text=f"Note {len(request.results('take_note'))}"
    )
    engine.start()
    jobs = [await engine.add_job(limits={"budget_usd": "0.05"}) for _ in range(3)]
    for job_id in jobs:
        await engine.until_status(job_id, JobStatus.WAITING)
        spent = (await engine.services.budget.summary(job_id)).spent_usd
        assert spent <= Decimal("0.05")
