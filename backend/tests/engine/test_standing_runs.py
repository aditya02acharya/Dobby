"""An hourly run that waits for somebody, with the engine at work."""

from dobby.contract import EndedBy, JobStatus, StandingWork, StandingWrite, Trigger, TriggerKind
from tests.support.web import Site

from .harness import Engine
from .script import Script, is_closing, use
from .test_closing import closes
from .test_whole_jobs import substantial

QUESTION = "Which depot is it about?"
HOUR = 3600


async def next_run(engine: Engine, work: StandingWork) -> str:
    """An hour passes. What waits ends first, and then the new run starts."""
    engine.clock.advance(HOUR)
    before = (await read(engine, work.id)).runs

    async def started() -> bool:
        await engine.services.scheduler.run_due()
        return (await read(engine, work.id)).runs > before

    await engine.until(started, "the next run")
    return (await read(engine, work.id)).last_job_id or ""


async def read(engine: Engine, work_id: str) -> StandingWork:
    return next(
        each for each in await engine.services.standing.visible(engine.owner) if each.id == work_id
    )


async def test_a_run_that_waits_ends_for_the_next_and_three_pause_the_work(
    engine: Engine, script: Script, site: Site
) -> None:
    script.triage = substantial()
    script.work = lambda r: (
        closes(r)
        if is_closing(r)
        else use(r, "open_point", question=QUESTION, why="They differ.", changes="result")
    )
    write = StandingWrite(
        title="Buses",
        request="Count the buses.",
        trigger=Trigger(kind=TriggerKind.CRON, cron="0 * * * *", timezone="UTC"),
    )
    work = await engine.services.standing.add(write, engine.owner)
    engine.start()
    first = await next_run(engine, work)
    waiting = await engine.until_status(first, JobStatus.WAITING)
    assert waiting.waiting_for == "question"
    second = await next_run(engine, work)
    outcome = await engine.outcome(first)
    assert (outcome.status, outcome.ended_by) == (JobStatus.PARTIAL, EndedBy.NEXT_RUN)
    assert any(QUESTION in gap.text for gap in outcome.gaps)

    await engine.until_status(second, JobStatus.WAITING)
    third = await next_run(engine, work)
    await engine.until_status(third, JobStatus.WAITING)
    engine.clock.advance(HOUR)

    async def paused() -> bool:
        await engine.services.scheduler.run_due()
        return not (await read(engine, work.id)).active

    await engine.until(paused, "the pause")
    assert (await read(engine, work.id)).runs == 3
    desk = await engine.services.desks.read(engine.owner)
    [said] = [each for each in desk.attention if each.kind == "standing"]
    assert said.text == "Buses was paused."
    assert said.detail.startswith("Three runs in a row waited for somebody")
