import asyncio

from sqlalchemy import select

from dobby.contract import StandingWrite
from dobby.store.tables import FileRow, JobFileRow, JobRow
from tests.standing.conftest import watching

HOUR = 3600


async def test_a_change_of_the_page_starts_a_run_that_knows_what_changed(office, page):
    work = await office.add(watching())
    assert await office.tick() == 0  # the first look only learns how the page is
    assert await office.tick(HOUR) == 0
    page.text = "The ticket costs 38 euros."
    assert await office.tick(HOUR) == 1
    [job] = await office.jobs(work.id)
    async with office.services.database.session() as session:
        file = await session.scalar(
            select(FileRow).join(JobFileRow).where(JobFileRow.job_id == job.id)
        )
        assert (await session.get_one(JobRow, job.id)).read_untrusted
    content = (await office.services.blobs.get(file.sha256)).decode()
    assert "38 euros" in content
    assert "https://example.com/fares" in content
    await office.finish(work.id, "Thirty-eight euros.")
    assert await office.tick(HOUR) == 0  # the same change is not found again


async def test_the_page_is_looked_at_only_when_due(office, page):
    await office.add(watching(minutes=60))
    for _ in range(5):
        await office.tick(900)
    assert len(page.looks) == 2


async def test_a_change_during_a_run_is_found_afterwards(office, page):
    work = await office.add(watching())
    await office.tick()
    page.text = "The ticket costs 38 euros."
    assert await office.tick(HOUR) == 1
    page.text = "The ticket costs 35 euros."
    assert await office.tick(HOUR) == 0
    await office.finish(work.id, "Thirty-eight euros.")
    assert await office.tick() == 1


async def test_a_page_that_cannot_be_reached_has_not_changed(office, page):
    work = await office.add(watching())
    await office.tick()
    page.text = ""
    assert await office.tick(HOUR) == 0
    assert "could not be read" in (await office.read(work.id)).last_change
    page.text = "The ticket costs 41 euros."
    assert await office.tick(4 * HOUR) == 0
    assert (await office.read(work.id)).last_change == "The page can be read again."


async def test_a_page_that_stays_away_pauses_the_work(office, page):
    work = await office.add(watching())
    page.text = ""
    for _ in range(20):
        await office.tick(24 * HOUR)
    work = await office.read(work.id)
    assert not work.active
    assert "could not be read 8 times in a row" in work.end_reason
    assert len(page.looks) == 8
    assert len(await office.notices()) == 1


async def test_another_page_starts_from_the_beginning(office, page):
    work = await office.add(watching())
    await office.tick()
    page.text = "Something else entirely."
    write = work.model_dump(include={"title", "request", "notify"}) | {
        "trigger": watching("https://example.com/other")
    }
    await office.services.standing.change(work.id, StandingWrite(**write), office.ann)
    assert await office.tick() == 0


async def test_a_slow_page_does_not_hold_up_the_others(office, page, monkeypatch):
    """Each of these looks ends only once all of them have begun."""
    begun = asyncio.Barrier(3)
    quick = office.services.fetcher.get

    async def slow(url: str, **how):
        await begun.wait()
        return await quick(url, **how)

    monkeypatch.setattr(office.services.fetcher, "get", slow)
    for number in range(3):
        await office.add(watching(f"https://example.com/{number}"))
    async with asyncio.timeout(20):
        await office.tick()
    assert len(page.looks) == 3
