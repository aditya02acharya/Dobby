"""Checks that end: after a repair, after two readings of the same work, or when money returns."""

from decimal import Decimal

from mock_gateway.errors import GatewayError

from dobby.contract import CheckStatus, JobStatus, Limits
from dobby.store.tables import CheckRow, ToolCallRow

from .harness import Engine
from .script import Script, answer, is_met, some_words, use, writes
from .test_whole_jobs import GOOD, substantial, writes_then_submits

FILE = "Bus report.md"
WHY = "The number is in the first sentence, so I leave it."


def not_met(request):
    return answer(
        request, verdict="not_met", seen="No number.", quote=some_words(request.last_user)
    )


def stands_by_it(engine: Engine):
    """Leaves the work as it is after the checks, and says why."""

    def work(request):
        engine.clock.advance(5)
        if not request.results("write_deliverable"):
            return writes(request, GOOD, FILE)
        return use(request, "submit", report=WHY if "Checks found" in str(request.messages) else "")

    return work


async def requirement(engine: Engine, job_id: str) -> CheckRow:
    rows = await engine.rows(CheckRow, job_id)
    return next(each for each in rows if each.name == "Requirement 1")


async def test_a_reviewer_that_is_wrong_twice(engine: Engine, script: Script) -> None:
    script.triage = substantial()
    script.work = stands_by_it(engine)
    script.review = lambda r: (
        not_met(r) if "how many buses are electric" in str(r.messages) else is_met(r)
    )
    engine.start()
    job_id = await engine.add_job()
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.PARTIAL
    assert (await engine.job(job_id)).repairs == 1, "one repair, and no second"
    check = await requirement(engine, job_id)
    assert (check.status, check.judged_again, check.objection) == (CheckStatus.FAILED, True, WHY)
    asked = [r for r in script.seen if r.wants("verdict", "quote")]
    assert not any(WHY in str(each.messages) for each in asked), "the reviewer is not told why"
    submits = [c for c in await engine.rows(ToolCallRow, job_id) if c.tool == "submit"]
    assert len(submits) == 2


async def test_a_reviewer_that_is_wrong_once(engine: Engine, script: Script) -> None:
    script.triage = substantial()
    script.work = stands_by_it(engine)
    judged = []

    def review(request):
        if "how many buses are electric" not in str(request.messages):
            return is_met(request)
        judged.append(request)
        return not_met(request) if len(judged) == 1 else is_met(request)

    script.review = review
    engine.start()
    job_id = await engine.add_job()
    await engine.until_done(job_id)
    check = await requirement(engine, job_id)
    assert check.status in (CheckStatus.COULD_NOT_RUN, CheckStatus.PASSED)
    assert (await engine.job(job_id)).repairs == 1


async def test_work_that_changed_is_judged_as_new(engine: Engine, script: Script) -> None:
    script.triage = substantial()

    def work(request):
        engine.clock.advance(5)
        done = len(request.results("write_deliverable"))
        if not done or (done == 1 and "Checks found" in str(request.messages)):
            return writes(request, GOOD if done else "Many buses run.", FILE)
        return use(request, "submit")

    script.work = work
    script.review = lambda r: is_met(r) if "104" in str(r.messages) else not_met(r)
    engine.start()
    job_id = await engine.add_job()
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, outcome.gaps
    assert not (await requirement(engine, job_id)).judged_again


async def test_money_that_runs_out_in_the_checks_is_asked_for(
    engine: Engine, script: Script
) -> None:
    """The work was done, and only its proof was missing. The result once went out as partial."""
    script.triage = substantial()
    script.work = writes_then_submits(filename=FILE)
    broke = True

    def review(request):
        if broke:
            raise GatewayError(402, "No credit left")
        return is_met(request)

    script.review = review
    engine.start()
    job_id = await engine.add_job()
    job = await engine.until_status(job_id, JobStatus.WAITING)
    assert (job.waiting_for, job.phase) == ("model", "check")
    broke = False
    await engine.services.terms.change_limits(job_id, Limits(budget_usd=Decimal(9)), engine.owner)
    await engine.services.terms.change_model(job_id, job.model, job.model, engine.owner)
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, outcome.gaps
    submits = [c for c in await engine.rows(ToolCallRow, job_id) if c.tool == "submit"]
    assert len(submits) == 1, "nothing was done again"


async def test_the_budget_runs_out_in_the_checks(engine: Engine, script: Script) -> None:
    script.triage = substantial()
    script.work = writes_then_submits(filename=FILE)
    engine.start()
    # A review sets aside more than this, however little it costs.
    review = Limits(budget_usd=Decimal("0.02"), budget_firm=True)
    limits_at_review = []
    original = engine.services.checks.run

    async def run(job_id, **more):
        if not limits_at_review:
            limits_at_review.append(True)
            await engine.services.terms.change_limits(job_id, review, engine.owner)
        return await original(job_id, **more)

    engine.services.checks.run = run
    job_id = await engine.add_job()
    job = await engine.until_status(job_id, JobStatus.WAITING)
    assert (job.waiting_for, job.phase) == ("limit", "check"), job.activity
    more = Limits(budget_usd=Decimal(5))
    await engine.services.terms.change_limits(job_id, more, engine.owner)
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, outcome.gaps
