"""A run that waits for a person, the next one that is due, and what is remembered for later."""

import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import select

from dobby.contract import CommandKind, CommandStatus, EndedBy, JobStatus, MaterialIn
from dobby.core.errors import Conflict, Forbidden, Invalid, NotFound
from dobby.jobs.state import NEXT_RUN
from dobby.store.tables import CommandRow, FileRow, JobRow, QuestionRow
from tests.standing.conftest import QUESTION, every_day_at_ten, watching, webhook

HOUR, DAY = 3600, 86400


async def commands(office, job_id: str) -> list[CommandRow]:
    async with office.services.database.session() as session:
        rows = await session.scalars(select(CommandRow).where(CommandRow.job_id == job_id))
        return list(rows)


async def questions(office, job_id: str) -> list[QuestionRow]:
    query = select(QuestionRow).where(QuestionRow.job_id == job_id).order_by(QuestionRow.number)
    async with office.services.database.session() as session:
        return list(await session.scalars(query))


async def status(office, job_id: str) -> JobStatus:
    async with office.services.database.session() as session:
        return (await session.get_one(JobRow, job_id)).status


async def answer(office, job: JobRow, words: str, **how) -> None:
    [point] = [each for each in await questions(office, job.id) if each.answer is None]
    how = {"for_later_runs": True} | how
    await office.services.briefs.answer(job.id, point.id, words, office.ann, **how)


# --- The next one is due -------------------------------------------------------------------------


@pytest.mark.parametrize("waiting_for", ["question", "approval", "limit"])
async def test_a_run_that_waits_for_a_person_gives_way_to_the_next(office, waiting_for):
    work = await office.add(every_day_at_ten())
    await office.tick(HOUR)
    first = await office.wait(work.id, waiting_for)
    assert await office.tick(DAY - 60) == 0
    assert await commands(office, first.id) == []  # nothing is due
    for _ in range(3):
        assert await office.tick(60) == 0
        [told] = await commands(office, first.id)  # once, however often the worker looks
        assert (told.kind, told.by, told.person_id) == (CommandKind.FINISH, NEXT_RUN, None)
        assert await status(office, first.id) == JobStatus.QUEUED
    await office.finish(work.id, status=JobStatus.PARTIAL, ended_by=EndedBy.NEXT_RUN)
    assert await office.tick() == 1
    assert len(await office.jobs(work.id)) == 2
    assert await office.tick() == 0


@pytest.mark.parametrize("waiting_for", ["model", "day_limit"])
async def test_a_run_that_waits_for_a_model_or_for_tomorrow_is_left_alone(office, waiting_for):
    work = await office.add(every_day_at_ten())
    await office.tick(HOUR)
    job = await office.wait(work.id, waiting_for)
    assert await office.tick(DAY) == 0
    assert await commands(office, job.id) == []
    assert await status(office, job.id) == JobStatus.WAITING


async def test_a_run_that_waits_again_after_it_was_told_is_not_told_again(office):
    work = await office.add(every_day_at_ten())
    await office.tick(HOUR)
    job = await office.wait(work.id)
    await office.tick(DAY)
    async with office.services.database.session() as session:
        for each in await session.scalars(select(CommandRow)):
            each.status = CommandStatus.APPLIED
    await office.wait(work.id, "limit")
    assert await office.tick(60) == 0
    assert len(await commands(office, job.id)) == 1


async def test_two_workers_tell_it_once(office):
    """Also while the worker that made it wait still holds it, so that it goes on waiting."""
    work = await office.add(every_day_at_ten())
    await office.tick(HOUR)
    job = await office.wait(work.id)
    services = office.services
    services.clock.advance(DAY)
    async with services.database.session() as session:
        row = await session.get_one(JobRow, job.id, with_for_update=True)
        row.lease_owner, row.lease_until = "w", services.clock.now() + timedelta(seconds=45)
        await services.commands.finish_for_the_next_run(session, row)
        other = asyncio.create_task(services.scheduler.run_due())
        await asyncio.sleep(0.5)  # it has looked, and waits for the job
        assert not other.done()
    assert await other == 0
    assert len(await commands(office, job.id)) == 1
    assert (await office.read(work.id)).active


async def test_a_delivery_waits_for_the_run_that_gives_way_to_it(office, client):
    work = await office.add(webhook())
    path = work.trigger.hook_path.removeprefix("/api")
    await client.post(path, json={"order": 1})
    assert await office.tick() == 1
    first = await office.wait(work.id)
    assert await office.tick(DAY) == 0
    assert await commands(office, first.id) == []
    await client.post(path, json={"order": 2})
    assert await office.tick() == 0
    assert len(await commands(office, first.id)) == 1
    await office.finish(work.id, status=JobStatus.PARTIAL)
    assert await office.tick() == 1
    async with office.services.database.session() as session:
        for file in await session.scalars(select(FileRow)):
            assert file.origin["how"] == "webhook"


async def test_only_a_page_that_changed_ends_the_run_that_waits(office, page):
    work = await office.add(watching(minutes=60 * 24))
    await office.tick()
    page.text = "The ticket costs 38 euros."
    assert await office.tick(DAY) == 1
    first = await office.wait(work.id)
    assert await office.tick(DAY) == 0
    assert await commands(office, first.id) == []
    page.text = "The ticket costs 35 euros."
    assert await office.tick(DAY) == 0
    assert len(await commands(office, first.id)) == 1
    looks = len(page.looks)
    assert await office.tick(60) == 0
    assert len(page.looks) == looks  # not while the run still finishes
    await office.finish(work.id, status=JobStatus.PARTIAL)
    assert await office.tick(60) == 1  # and not only a day later


async def test_running_it_by_hand_does_not_end_the_one_that_waits(office):
    work = await office.add(every_day_at_ten())
    await office.tick(HOUR)
    job = await office.wait(work.id)
    with pytest.raises(Conflict, match="still under way"):
        await office.services.standing.run_now(work.id, office.ann)
    assert await commands(office, job.id) == []


async def test_three_runs_in_a_row_that_waited_in_vain_pause_the_work(office):
    work = await office.add(every_day_at_ten())
    ends = [(JobStatus.BLOCKED, EndedBy.HANDED_IN), (JobStatus.PARTIAL, EndedBy.HANDED_IN)]
    ends += [(JobStatus.PARTIAL, EndedBy.NEXT_RUN)] * 3
    for how, ended_by in ends:
        assert await office.tick(DAY) == 1
        await office.finish(work.id, status=how, headline="No class was named.", ended_by=ended_by)
    assert await office.tick(DAY) == 0
    assert await office.paused() == [
        "Fares was paused. Three runs in a row waited for somebody until the next one was due. "
        "No class was named."
    ]


async def test_a_third_run_that_ends_while_the_worker_looks_starts_no_fourth(office, monkeypatch):
    work = await office.add(every_day_at_ten())
    for _ in range(3):
        assert await office.tick(DAY) == 1
        await office.finish(work.id, status=JobStatus.PARTIAL, ended_by=EndedBy.NEXT_RUN)

    async def none_yet() -> list[str]:
        return []

    with monkeypatch.context() as patch:
        patch.setattr(office.services.scheduler._reports, "waiting", none_yet)
        assert await office.tick(DAY) == 0
    [said] = await office.paused()
    assert said.startswith("Fares was paused. Three runs in a row waited")
    await office.tick()
    assert await office.paused() == [said]
    assert len(await office.jobs(work.id)) == 3


async def test_blocked_and_waiting_runs_count_together(office):
    work = await office.add(every_day_at_ten())
    ends = [EndedBy.NEXT_RUN, EndedBy.HANDED_IN, EndedBy.NEXT_RUN]
    for ended_by in ends:
        assert await office.tick(DAY) == 1
        waited = ended_by == EndedBy.NEXT_RUN
        how = JobStatus.PARTIAL if waited else JobStatus.BLOCKED
        await office.finish(work.id, status=how, ended_by=ended_by)
    await office.tick()
    assert "The last 3 runs ended without" in (await office.read(work.id)).end_reason


# --- Answers for later runs ----------------------------------------------------------------------


async def test_an_answer_for_later_runs_is_known_to_the_next_one(office):
    work = await office.add(every_day_at_ten())
    await office.tick(HOUR)
    first = await office.wait(work.id)
    await answer(office, first, "The cheapest")
    [kept] = (await office.read(work.id)).answers
    assert (kept.question, kept.answer, kept.by) == (QUESTION, "The cheapest", "Ann")
    await office.finish(work.id)
    assert await office.tick(DAY) == 1
    [known] = await questions(office, (await office.jobs(work.id))[-1].id)
    assert (known.number, known.text, known.answer) == (1, QUESTION, "The cheapest")
    assert (known.answered_by, known.is_open) == ("Ann", False)
    # Asked all the same, the later answer replaces the first.
    second = await office.wait(work.id)
    await answer(office, second, "Business")
    assert [each.answer for each in (await office.read(work.id)).answers] == ["Business"]


async def test_an_answer_counts_for_this_run_only_unless_it_says_so(office):
    work = await office.add(every_day_at_ten())
    await office.tick(HOUR)
    await answer(office, await office.wait(work.id), "Business", for_later_runs=False)
    assert (await office.read(work.id)).answers == []


async def test_what_cannot_be_kept_is_refused_and_answers_nothing(office):
    work = await office.add(every_day_at_ten())
    await office.tick(HOUR)
    job = await office.wait(work.id)
    with pytest.raises(Invalid, match="would not have the file"):
        await answer(office, job, "As in this file", materials=[MaterialIn(file_id="fil_1")])
    async with office.services.database.session() as session:
        (await session.get_one(JobRow, job.id)).standing_id = None
    with pytest.raises(Invalid, match="no later runs"):
        await answer(office, job, "Business")
    [point] = await questions(office, job.id)
    assert point.answer is None


async def test_a_kept_answer_can_be_forgotten(office, client):
    work = await office.add(every_day_at_ten())
    await office.tick(HOUR)
    await answer(office, await office.wait(work.id), "Business")
    assert (await client.delete(f"/standing/{work.id}/answers/2")).status_code == 404
    left = await client.delete(f"/standing/{work.id}/answers/1")
    assert (left.status_code, left.json()["answers"]) == (200, [])
    with pytest.raises(NotFound):
        await office.services.standing.forget_answer(work.id, 1, office.ann)
    await office.finish(work.id)
    await office.tick(DAY)
    assert await questions(office, (await office.jobs(work.id))[-1].id) == []


async def test_only_whoever_may_change_the_work_forgets_an_answer(office, people):
    work = await office.add(every_day_at_ten(), recipients=[people["Max"].id])
    with pytest.raises(Forbidden):
        await office.services.standing.forget_answer(work.id, 1, people["Max"])
