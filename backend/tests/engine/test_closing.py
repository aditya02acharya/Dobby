"""A finish, a deadline and a standstill leave a file with what was found."""

from datetime import timedelta
from decimal import Decimal

import pytest
from mock_gateway.errors import GatewayError

from dobby.budget.prices import Prices
from dobby.contract import CommandKind, EndedBy, JobStatus, Limits, SpendPurpose, StrandRole
from dobby.engine.ending import NEXT_RUN, ahead, size_of_step
from dobby.store.tables import JobBudgetRow, StrandRow, StrandStatus, ToolCallRow
from tests.support.rows import MOMENT
from tests.support.web import Site

from .delegation import (
    REPORT,
    TOPICS,
    Assistants,
    assignments,
    pages,
    patient_lead,
    topic_of,
    until_asked,
)
from .harness import Engine
from .script import Reply, Script, is_closing, submits, use, writes
from .test_whole_jobs import substantial


def closes(request) -> Reply:
    """Writes down what it was shown, and nothing else."""
    if request.results("write_deliverable"):
        return submits(request)
    shown = "\n".join(m.text for m in request.messages if m.role == "user")
    found = [line for line in shown.splitlines() if line.startswith("- ") and "[^c" in line]
    text = "\n".join(["# Buses", "", *dict.fromkeys(found), "", "The rest is not known yet."])
    return writes(request, text, REPORT)


@pytest.fixture
def world(site: Site, script: Script) -> Assistants:
    pages(site)
    script.triage = substantial()
    script.work = lambda request: closes(request) if is_closing(request) else patient_lead(request)
    script.assistant = crew = Assistants(site, notes=9, seconds=0.4)
    return crew


async def test_finishing_while_assistants_work(
    engine: Engine, script: Script, world: Assistants
) -> None:
    engine.start()
    job_id = await engine.add_job()
    await until_asked(engine, script, 3)
    await engine.tell(job_id, CommandKind.FINISH)
    outcome = await engine.until_done(job_id)
    assert outcome.status in (JobStatus.COMPLETE, JobStatus.PARTIAL), outcome.gaps
    assert outcome.ended_by == EndedBy.FINISH
    text = await engine.text(job_id, REPORT)
    for name in TOPICS:
        assert f"{name} runs" in text
    assert text.count("[^c") == 3
    crew = [e for e in await engine.rows(StrandRow, job_id) if e.role == StrandRole.ASSISTANT]
    assert {each.status for each in crew} == {StrandStatus.STOPPED}
    assert all("[^c" in each.result for each in crew)
    asked = [each for each in script.work_requests if is_closing(each)]
    assert len(asked) == 2
    assert not asked[0].offers("search_web")
    assert not asked[0].offers("delegate")
    purposes = [e.purpose for e in await engine.services.budget.entries(job_id)]
    assert purposes.count(SpendPurpose.CLOSING) == 2


async def test_a_deadline_while_assistants_work(
    engine: Engine, script: Script, world: Assistants
) -> None:
    engine.start()
    deadline = engine.clock.now() + timedelta(hours=1)
    job_id = await engine.add_job(limits={"deadline_at": deadline.isoformat()})
    await until_asked(engine, script, 3)
    engine.clock.advance(55 * 60)
    outcome = await engine.until_done(job_id)
    assert outcome.ended_by == EndedBy.DEADLINE
    assert outcome.status != JobStatus.BLOCKED
    assert engine.clock.now() < deadline
    assert (await engine.text(job_id, REPORT)).count("[^c") == 3


async def test_when_nobody_can_write_code_leaves_what_was_found(
    engine: Engine, script: Script, world: Assistants
) -> None:
    def work(request):
        if is_closing(request):
            raise GatewayError(402, "No credit left")
        return patient_lead(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job()
    await until_asked(engine, script, 3)
    await engine.tell(job_id, CommandKind.FINISH)
    outcome = await engine.until_done(job_id)
    assert outcome.status != JobStatus.BLOCKED
    text = await engine.text(job_id, REPORT)
    assert text.startswith("This was not written up in time.")
    assert "Birch runs 52 electric buses in 2025. [^c" in text


async def test_a_file_that_is_up_to_date_is_not_written_again(
    engine: Engine, script: Script, world: Assistants
) -> None:
    def work(request):
        if not request.results("write_deliverable"):
            return writes(request, "104 buses are electric.", REPORT)
        return use(request, "list_files").delivered(seconds=0.5)

    script.work = work
    engine.start()
    job_id = await engine.add_job()

    async def written() -> bool:
        return len(script.work_requests) >= 2

    await engine.until(written)
    await engine.tell(job_id, CommandKind.FINISH)
    await engine.until_done(job_id)
    assert not [each for each in script.work_requests if is_closing(each)]


async def test_an_instruction_after_a_finish_is_work_again(
    engine: Engine, script: Script, world: Assistants
) -> None:
    def work(request):
        if is_closing(request):
            return closes(request).delivered(seconds=1)
        if request.results("write_deliverable"):
            return submits(request)
        if "Take your time" in str(request.messages):
            return writes(request, "104 buses are electric.", REPORT)
        return use(request, "delegate", assignments=assignments())

    script.work = work
    engine.start()
    job_id = await engine.add_job()
    await until_asked(engine, script, 3)
    await engine.tell(job_id, CommandKind.FINISH)

    async def closing() -> bool:
        return any(map(is_closing, script.work_requests))

    await engine.until(closing)
    await engine.tell(job_id, CommandKind.STEER, "Take your time after all.")
    outcome = await engine.until_done(job_id)
    assert outcome.ended_by == EndedBy.HANDED_IN
    assert (await engine.job(job_id)).closing_steps is None


async def test_who_goes_round_in_circles_is_stopped_and_writes_down_what_there_is(
    engine: Engine, script: Script, world: Assistants
) -> None:
    script.work = lambda r: closes(r) if is_closing(r) else use(r, "list_files")
    engine.start()
    job_id = await engine.add_job()
    outcome = await engine.until_done(job_id)
    assert outcome.ended_by == EndedBy.STUCK
    calls = await engine.rows(ToolCallRow, job_id)
    assert [each.tool for each in calls[-2:]] == ["write_deliverable", "submit"]


async def test_the_next_run_ends_this_one(
    engine: Engine, script: Script, world: Assistants
) -> None:
    script.work = lambda r: (
        closes(r)
        if is_closing(r)
        else use(r, "open_point", question="Which one?", why="It matters", changes="result")
    )
    engine.start()
    job_id = await engine.add_job()
    await engine.until_status(job_id, JobStatus.WAITING)
    nobody = engine.owner.model_copy(update={"name": NEXT_RUN})
    engine.owner = nobody
    await engine.tell(job_id, CommandKind.FINISH)
    assert (await engine.until_done(job_id)).ended_by == EndedBy.NEXT_RUN


async def test_money_for_closing_is_kept_from_the_first_step(
    engine: Engine, script: Script, world: Assistants
) -> None:
    script.work = lambda request: use(
        request, "take_note", text=f"Note {len(request.results('take_note'))}"
    )
    engine.start()
    job_id = await engine.add_job(limits={"budget_usd": "0.50", "budget_firm": True})
    job = await engine.until_status(job_id, JobStatus.WAITING)
    assert job.waiting_for == "limit"
    async with engine.services.database.session() as session:
        budget = await session.get_one(JobBudgetRow, job_id)
    assert budget.closing_usd > 0
    script.work = closes
    await engine.tell(job_id, CommandKind.FINISH)
    await engine.until_done(job_id)
    assert (await engine.text(job_id, REPORT)).startswith("# Buses")


async def test_one_that_says_nothing_more_is_named_as_that(
    engine: Engine, script: Script, world: Assistants
) -> None:
    script.work = lambda _: Reply(text="Everything is done.")
    engine.start()
    job_id = await engine.add_job()
    assert (await engine.until_done(job_id)).ended_by == EndedBy.SILENT


@pytest.mark.parametrize(
    ("minutes", "working", "expected"),
    [(60, None, 6), (60, 120, 6), (7 * 24 * 60, 120, 12), (20, None, 3), (6, None, 2)],
)
def test_how_long_before_the_deadline(minutes: int, working: int | None, expected: float) -> None:
    limits = Limits(deadline_at=MOMENT + timedelta(minutes=minutes), working_minutes=working)
    assert ahead(limits, MOMENT) == timedelta(minutes=expected)


def test_what_a_closing_step_may_cost() -> None:
    million = Decimal(1_000_000)
    usual = Prices(3 / million, 15 / million, cache_write=Decimal("3.75") / million)
    dear = Prices(10 / million, 50 / million, cache_write=Decimal("12.5") / million)
    work = Decimal("4.25")
    assert size_of_step(usual, 2_000, work).answer == 8_000
    assert size_of_step(dear, 2_000, work).answer == 4_000
    for prices in (usual, dear):
        assert 0 < size_of_step(prices, 2_000, work).usd <= work / 5
    assert size_of_step(usual, 2_000, Decimal("0.10")) == size_of_step(dear, 2_000, Decimal(0))
    assert size_of_step(usual, 40_000, None).question == 80_000, "what binds it is never cut"
    assert size_of_step(None, 2_000, work).usd == 0


async def test_a_report_that_was_not_written_up_is_shown_again(
    engine: Engine, script: Script, world: Assistants
) -> None:
    """The view is made anew, so what the lead had only read would be gone from it."""
    world.notes, world.seconds = 0, 0.1
    world.report = lambda request: f"Only the report says that {topic_of(request)} has a spare bus."

    def work(request):
        if is_closing(request):
            return closes(request)
        if not request.results("delegate"):
            return use(request, "delegate", assignments=assignments())
        return use(request, "take_note", text=f"Note {len(request.results())}").delivered(seconds=1)

    script.work = work
    engine.start()
    job_id = await engine.add_job()

    async def has_the_reports() -> bool:
        return any(each.results("delegate") for each in script.work_requests)

    await engine.until(has_the_reports)
    await engine.tell(job_id, CommandKind.FINISH)
    await engine.until_done(job_id)
    first = next(each for each in script.work_requests if is_closing(each))
    for name in TOPICS:
        assert f"Only the report says that {name} has a spare bus." in str(first.messages)
