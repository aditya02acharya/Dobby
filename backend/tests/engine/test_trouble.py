"""Everything that can stand in the way, and what a person then sees."""

import asyncio
from datetime import timedelta
from decimal import Decimal

import pytest
from mock_gateway.errors import GatewayError
from mock_gateway.request import ToolCall
from sqlalchemy.exc import OperationalError

from dobby.contract import FINAL_STATUSES, ActionStatus, JobStatus, Limits
from dobby.store.tables import CutRow, DecisionRow, JobRow, NoteRow, SourceRow, ToolCallRow
from tests.support.smtp import MailServer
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
    assert (job.outages, job.failures, job.trouble_with) == (1, 0, "model")
    script.work = writes_then_submits()
    engine.clock.advance(60)
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    assert (await engine.job(job_id)).outages == 0


async def test_what_is_down_now_is_not_blamed_for_what_was_down_before(
    engine: Engine, script: Script
) -> None:
    """The desk says since when it has not answered."""

    def down(_):
        raise GatewayError(529, "Overloaded")

    script.work = down
    job_id = await engine.add_job()
    engine.start()

    async def tried(times: int) -> JobRow | None:
        job = await engine.job(job_id)
        return job if job.outages == times and job.wake_at else None

    before = (await engine.until(lambda: tried(1))).trouble_since
    async with engine.services.database.session() as session:
        (await session.get_one(JobRow, job_id)).trouble_with = "sandbox"
    engine.clock.advance(60)
    job = await engine.until(lambda: tried(2))
    assert (job.trouble_with, job.trouble_since) == ("", before)


async def test_a_model_without_tool_calling_works_through_its_text(engine: Engine) -> None:
    engine.start()
    job_id = await engine.add_job(model=f"{engine.gateway_id}/mock/toolless")
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, outcome.gaps
    assert "104" in await engine.text(job_id)
    calls = await engine.rows(ToolCallRow, job_id)
    assert [each.tool for each in calls] == ["write_deliverable", "submit"]


@pytest.mark.parametrize("model", ["mock/priceless", "mock/gone"])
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

    monkeypatch.setattr(engine.services.kept_in_jobs, "beside", broken)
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
        if request.results("open_point")
        else use(request, "open_point", question="Which one?", why="It matters", changes="result")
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
        following = f"<p><a href='/{number + 1}'>The next depot</a></p>"
        site.html(f"/{number}", f"<title>Depot {number}</title>{following}{article}")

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
        assert "State how many buses are electric" in request.told
    decisions = [each.text for each in await engine.rows(DecisionRow, job_id)]
    assert sum("reads too little at once" in text for text in decisions) == 1
    assert {each.reason for each in await engine.rows(CutRow, job_id)} == {"start", "size"}
    assert not await engine.rows(NoteRow, job_id), "a question more would not fit"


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


async def test_the_day_limit_is_a_wait_of_its_own_that_ends_with_the_day(
    engine: Engine, script: Script
) -> None:
    script.work = writes_then_submits()
    settings = await engine.services.preferences.get()
    settings.organisation.max_day_usd = Decimal("0.0001")
    await engine.services.preferences.put(settings, engine.owner.name)
    engine.start()
    job_id = await engine.add_job()
    job = await engine.until_status(job_id, JobStatus.WAITING)
    assert job.waiting_for == "day_limit", job.activity
    assert "today's limit for all jobs" in job.activity
    assert job.wake_at == engine.clock.now().replace(hour=0, minute=0) + timedelta(days=1)
    # A larger budget of its own is no help, because that was never the obstacle.
    await engine.services.terms.change_limits(job_id, Limits(budget_usd=Decimal(9)), engine.owner)
    await asyncio.sleep(1)  # it is woken, tries, and waits again
    assert (await engine.until_status(job_id, JobStatus.WAITING)).waiting_for == "day_limit"
    settings.organisation.max_day_usd = Decimal(50)
    await engine.services.preferences.put(settings, engine.owner.name)
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE


async def test_ten_minutes_without_a_gateway_cost_a_few_attempts_and_nothing_else(
    engine: Engine, script: Script
) -> None:
    """The waits between attempts grow, so a long outage is not a storm of calls, and what was
    done before it is neither lost nor done again."""
    script.triage = substantial()
    began = engine.clock.now()
    attempts: list[float] = []

    def work(request):
        if not request.results("write_deliverable"):
            return writes(request, GOOD, "Bus report.md")
        outage = (engine.clock.now() - began).total_seconds()
        if outage < 600:
            attempts.append(outage)
            raise GatewayError(503, "Service unavailable")
        return submits(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job()

    async def waiting_or_done() -> JobRow | None:
        job = await engine.job(job_id)
        resting = (
            job.status == JobStatus.QUEUED and job.wake_at and job.wake_at > engine.clock.now()
        )
        return job if resting or job.status in FINAL_STATUSES else None

    rests = 0
    while (job := await engine.until(waiting_or_done)).status not in FINAL_STATUSES:
        assert job.wake_at is not None
        assert "Trying again" in job.activity
        rests += 1
        engine.clock.advance((job.wake_at - engine.clock.now()).total_seconds() + 1)
    outcome = await engine.outcome(job_id)
    assert outcome.status == JobStatus.COMPLETE, outcome
    assert 1 <= rests <= 6  # 30 s, then 1, 2, 4 and 8 minutes
    assert len(attempts) <= 6 * 4, attempts  # the client asks a few times before it gives up
    (deliverable,) = await engine.services.deliverables.of_job(job_id)
    assert deliverable.current_version == 1
    job = await engine.job(job_id)
    assert (job.outages, job.failures) == (0, 0)
    assert (await engine.services.budget.summary(job_id)).reserved_usd == 0


async def test_a_database_that_goes_away_is_no_fault_of_a_tool(
    engine: Engine, script: Script, mail: MailServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The agent was once told that the tool is broken and to go another way, and the email that
    was asked for was then never proposed."""
    propose = engine.services.actions.propose
    attempts = 0

    async def gone_once(*arguments, **more):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise OperationalError("SELECT 1", {}, Exception("server closed the connection"))
        return await propose(*arguments, **more)

    monkeypatch.setattr(engine.services.actions, "propose", gone_once)

    def work(request):
        if not request.results("propose_email"):
            return use(request, "propose_email", to=["a@example.com"], subject="Buses", body="104")
        return writes_then_submits()(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job()

    async def waits() -> JobRow | None:
        job = await engine.job(job_id)
        return job if job.status == JobStatus.QUEUED and job.wake_at else None

    job = await engine.until(waits)
    assert "The database could not be reached." in job.activity
    engine.clock.advance(60)
    await engine.until_status(job_id, JobStatus.WAITING)
    (action,) = await engine.services.actions.of_job(job_id)
    assert action.status == ActionStatus.PROPOSED
    (call,) = [c for c in await engine.rows(ToolCallRow, job_id) if c.tool == "propose_email"]
    assert "interrupted" not in call.result
    assert "fault in Dobby" not in call.result
    assert mail.raw == []


async def test_a_database_error_that_never_ends_is_shown_to_a_person(
    engine: Engine, script: Script, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The database can refuse one thing for ever and be up all the same. The job tried again
    without end and told people to wait."""

    async def refuses(*_, **__):
        raise OperationalError("INSERT", {}, Exception("index row size exceeds the maximum"))

    monkeypatch.setattr(engine.services.actions, "propose", refuses)
    script.work = lambda request: use(
        request, "propose_email", to=["a@example.com"], subject="Buses", body="104"
    )
    engine.start()
    job_id = await engine.add_job()
    for failures in (1, 2):

        async def failed(failures: int = failures) -> bool:
            job = await engine.job(job_id)
            return job.failures == failures and job.status == JobStatus.QUEUED

        await engine.until(failed)
        engine.clock.advance(1_000)
    job = await engine.until_status(job_id, JobStatus.PAUSED)
    assert "tried 3 times" in job.activity


async def test_a_long_outage_does_not_use_up_the_attempts_for_other_faults(
    engine: Engine, script: Script, monkeypatch: pytest.MonkeyPatch
) -> None:
    """After an evening without a network, one database error paused the job at once and said that
    it had been tried five times."""

    async def refuses(*_, **__):
        async with engine.services.database.session() as session:
            job = await session.get_one(JobRow, job_id)
            job.outages = 4  # the last step that went well was before the network was away
        raise OperationalError("INSERT", {}, Exception("the server is starting up"))

    monkeypatch.setattr(engine.services.actions, "propose", refuses)
    script.work = lambda request: use(
        request, "propose_email", to=["a@example.com"], subject="Buses", body="104"
    )
    job_id = await engine.add_job()
    engine.start()

    async def tried() -> JobRow | None:
        job = await engine.job(job_id)
        return job if job.failures else None

    job = await engine.until(tried)
    assert (job.failures, job.status) == (1, JobStatus.QUEUED), job.activity
