from dobby.contract import JobStatus, NotifyWhen
from dobby.organisation.access import Authority, require_job
from tests.standing.conftest import every_day_at_ten

DAY = 86400
FARES = "The ticket to Oslo costs 41 euros."


async def run(office, work, text: str = "", **how) -> None:
    """One day passes, and the run of that day ends with this report."""
    assert await office.tick(DAY) == 1
    await office.finish(work.id, text, **how)
    await office.tick()


async def test_the_first_result_is_news_and_then_only_changes(office):
    work = await office.add(every_day_at_ten())
    await run(office, work, FARES)
    assert await office.news(work.id) == [1]
    await run(office, work, "A ticket to Oslo costs 41 euros.", headline="Fares are the same.")
    assert await office.news(work.id) == [1]
    assert (await office.read(work.id)).last_change == "Nothing new."
    await run(office, work, FARES.replace("41", "38"))
    assert await office.news(work.id) == [1, 3]
    assert "38 euros" in (await office.read(work.id)).last_change


async def test_small_changes_add_up_to_news(office):
    """What people last heard is the measure, not the run before."""
    work = await office.add(every_day_at_ten(), notify=NotifyWhen.ON_CHANGE)
    await run(office, work, FARES)
    await run(office, work, FARES.replace("41", "42"))
    await run(office, work, FARES)
    assert await office.news(work.id) == [1, 2, 3]


async def test_every_result_when_asked_for(office):
    work = await office.add(every_day_at_ten(), notify=NotifyWhen.ALWAYS)
    await run(office, work, FARES)
    await run(office, work, FARES)
    assert await office.news(work.id) == [1, 2]


async def test_only_problems_when_asked_for(office):
    work = await office.add(every_day_at_ten(), notify=NotifyWhen.ON_PROBLEM)
    problem = {"status": JobStatus.BLOCKED, "headline": "The site asks for a password."}
    await run(office, work, FARES)
    assert await office.news(work.id) == []
    await run(office, work, **problem)
    await run(office, work, **problem)
    assert await office.news(work.id) == [2]
    await run(office, work, FARES)
    await run(office, work, **problem)
    assert await office.news(work.id) == [2, 5]  # it went away in between, so it is news again


async def test_a_different_problem_is_news(office):
    work = await office.add(every_day_at_ten())
    await run(office, work, status=JobStatus.BLOCKED, headline="The site asks for a password.")
    await run(office, work, status=JobStatus.BLOCKED, headline="No search provider answers.")
    assert await office.news(work.id) == [1, 2]


async def test_the_recipients_may_open_the_job(office, people):
    work = await office.add(every_day_at_ten(), recipients=[people["Vic"].id])
    await run(office, work, FARES)
    [job] = await office.jobs(work.id)
    async with office.services.database.session() as session:
        await require_job(session, people["Vic"], job.id, Authority.VIEW)


async def test_the_same_result_is_no_news_after_the_told_job_was_deleted(office):
    work = await office.add(every_day_at_ten())
    await run(office, work, FARES)
    [told] = await office.jobs(work.id)
    await run(office, work, FARES)
    await office.services.jobs.delete(told.id, office.ann)
    await run(office, work, FARES)
    assert await office.news(work.id) == []


async def test_a_cancelled_run_is_not_what_the_next_one_is_compared_with(office):
    work = await office.add(every_day_at_ten(), notify=NotifyWhen.ALWAYS)
    await run(office, work, FARES)
    await run(office, work, status=JobStatus.CANCELLED, headline="Cancelled.")
    await run(office, work, FARES)
    assert (await office.read(work.id)).last_change == "Nothing new."
    assert await office.news(work.id) == [1, 3]


async def test_each_run_keeps_what_was_new_in_it(office):
    work = await office.add(every_day_at_ten())
    await run(office, work, FARES)
    await run(office, work, FARES.replace("41", "38"))
    await run(office, work, FARES.replace("41", "38"))
    details = [await office.services.jobs.detail(job.id) for job in await office.jobs(work.id)]
    first, second, third = [each.news for each in details]
    assert first
    assert second
    assert "38 euros" in second
    assert "38 euros" not in first
    assert third == ""
