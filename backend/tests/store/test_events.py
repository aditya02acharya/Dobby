import asyncio
import random
from collections.abc import AsyncGenerator

import pytest
from sqlalchemy import func, select, text

from dobby.contract import LiveEvent, TraceEvent
from dobby.store.events import EventLog
from dobby.store.listener import LIVE_CHANNEL
from dobby.store.session import Database
from dobby.store.tables import EventRow
from tests.support.clock import FakeClock
from tests.support.rows import job_row


@pytest.fixture
async def events(database: Database, clock: FakeClock) -> AsyncGenerator[EventLog]:
    log = EventLog(database, clock)
    yield log
    await log.close()


async def append(database: Database, events: EventLog, type_: str = "milestone") -> int:
    async with database.session() as session:
        return await events.append(session, None, type_, {})


async def take(events: EventLog, count: int, after: int = 0) -> list[int]:
    found = []
    async with asyncio.timeout(10):
        async for event in events.follow(after):
            found.append(event.seq)
            if len(found) == count:
                break
    return found


async def test_an_event_is_stored_with_its_change_or_not_at_all(database, events, clock):
    with pytest.raises(RuntimeError):
        async with database.session() as session:
            await events.append(session, None, "milestone", {})
            raise RuntimeError
    assert await events.read() == []

    async with database.session() as session:
        job = job_row()
        session.add(job)
        seq = await events.append(session, job.id, "job.created", {"title": "é\x00"}, "Ann")
    [event] = await events.read()
    assert event == TraceEvent(
        seq=seq,
        job_id=job.id,
        type="job.created",
        actor="Ann",
        at=clock.now(),
        data={"title": "é\ufffd"},
    )


async def test_follow_replays_and_then_tails(database, events):
    old = [await append(database, events) for _ in range(3)]
    follower = asyncio.create_task(take(events, 4, after=old[0]))
    await asyncio.sleep(0.3)
    new = [await append(database, events) for _ in range(2)]
    assert await follower == [*old[1:], *new]


async def test_a_later_event_waits_for_an_earlier_one_that_commits_after_it(database, events):
    async with database.session() as slow:
        first = await events.append(slow, None, "milestone", {})
        second = await append(database, events)
        assert second > first
        assert await events.read() == []
        assert await events.head() < first
        follower = asyncio.create_task(take(events, 2))
        await asyncio.sleep(0.3)
        assert not follower.done()
    assert await follower == [first, second]


async def test_a_transaction_that_rolls_back_does_not_hold_up_the_rest(database, events):
    follower = asyncio.create_task(take(events, 1))
    with pytest.raises(RuntimeError):
        async with database.session() as slow:
            await events.append(slow, None, "milestone", {})
            later = await append(database, events)
            await asyncio.sleep(0.2)
            raise RuntimeError
    assert await follower == [later]


async def test_a_slow_transaction_that_wrote_no_event_holds_up_nothing(database, events):
    async with database.session() as other:
        await other.execute(text("SELECT pg_current_xact_id()"))
        seq = await append(database, events)
        assert await take(events, 1) == [seq]


async def test_writers_do_not_wait_for_each_other(database, events):
    async with database.session() as one, database.session() as two, asyncio.timeout(2):
        await events.append(one, None, "milestone", {})
        await events.append(two, None, "milestone", {})
        await events.append(one, None, "milestone", {})


async def test_nothing_is_missed_or_repeated_among_concurrent_writers(database, events, clock):
    """Followers join at different times while transactions commit and roll back out of order."""
    writers, rounds = 12, 15
    chance = random.Random(7)
    committed: list[int] = []

    async def write() -> None:
        for _ in range(rounds):
            seqs = []
            try:
                async with database.session() as session:
                    for _ in range(chance.randint(1, 3)):
                        seqs.append(await events.append(session, None, "milestone", {}))
                        await asyncio.sleep(chance.random() * 0.01)
                    if chance.random() < 0.25:
                        raise RuntimeError
            except RuntimeError:
                continue
            committed.extend(seqs)

    async def follow(delay: float, seen: list[int]) -> None:
        await asyncio.sleep(delay)
        log = EventLog(database, clock)  # with its own connection, like another process
        try:
            async for event in log.follow(0):
                seen.append(event.seq)
        finally:
            await log.close()

    logs: list[list[int]] = [[] for _ in range(4)]
    followers = [asyncio.create_task(follow(i * 0.1, seen)) for i, seen in enumerate(logs)]
    await asyncio.gather(*(write() for _ in range(writers)))
    async with asyncio.timeout(10):
        while any(len(seen) < len(committed) for seen in logs):
            await asyncio.sleep(0.02)
    for follower in followers:
        follower.cancel()
    await asyncio.gather(*followers, return_exceptions=True)
    for seen in logs:
        assert seen == sorted(committed)


async def test_paging_by_job_is_safe_to_continue_from(database, events):
    async with database.session() as session:
        mine, other = job_row(), job_row()
        session.add_all([mine, other])
        seqs = [
            await events.append(session, job.id, "milestone", {"n": n})
            for n in range(5)
            for job in (mine, other)
        ]
    first = await events.read(job_id=mine.id, limit=3)
    rest = await events.read(first[-1].seq, job_id=mine.id, limit=3)
    assert [event.seq for event in first + rest] == seqs[::2]


async def test_replay_is_complete_when_it_takes_several_pages(database, events):
    async with database.session() as session:
        seqs = [await events.append(session, None, "milestone", {}) for _ in range(1100)]
    assert await take(events, 1100) == seqs


async def test_following_survives_a_lost_connection(database, events):
    follower = asyncio.create_task(take(events, 2))
    first = await append(database, events)
    await asyncio.sleep(0.2)
    async with database.session() as session:
        ended = await session.scalar(
            text(
                "SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity "
                "WHERE query LIKE 'LISTEN%' AND datname = current_database()"
            )
        )
        assert ended == 1
    second = await append(database, events)
    assert await follower == [first, second]


async def next_live(events: EventLog, received: list[LiveEvent]) -> None:
    async for event in events.stream(0):
        if isinstance(event, LiveEvent):
            received.append(event)


async def test_live_text_arrives_whole_and_is_not_stored(database, events):
    received: list[LiveEvent] = []
    listener = asyncio.create_task(next_live(events, received))
    await asyncio.sleep(0.3)
    long_text = "Größe — 測定 🙂 " * 2000  # far beyond one notification
    await events.live("job_1", "draft", {"text": long_text})
    async with asyncio.timeout(5):
        while not received:
            await asyncio.sleep(0.01)
    listener.cancel()
    assert received == [LiveEvent(job_id="job_1", kind="draft", data={"text": long_text})]
    async with database.session() as session:
        assert await session.scalar(select(func.count()).select_from(EventRow)) == 0


async def test_live_text_that_ends_in_half_a_character_still_arrives(events):
    received: list[LiveEvent] = []
    listener = asyncio.create_task(next_live(events, received))
    await asyncio.sleep(0.3)
    await events.live("job_1", "draft", {"text": "Done \ud83d"})
    async with asyncio.timeout(5):
        while not received:
            await asyncio.sleep(0.01)
    listener.cancel()
    assert received[0].data == {"text": "Done ?"}


async def test_busy_live_text_does_not_delay_stored_events(database, events):
    """A writer that rolls back sends no notification, so only looking again finds the rest."""

    async def write_live_text() -> None:
        payload = '0:0:1:{"job_id":"job_1","kind":"draft","data":{}}'
        while True:
            async with database.session() as session:
                await session.execute(select(func.pg_notify(LIVE_CHANNEL, payload)))
            await asyncio.sleep(0.01)

    follower = asyncio.create_task(take(events, 1))
    await asyncio.sleep(0.3)
    noise = asyncio.create_task(write_live_text())
    with pytest.raises(RuntimeError):
        async with database.session() as slow:
            await events.append(slow, None, "milestone", {})
            later = await append(database, events)
            await asyncio.sleep(0.2)
            raise RuntimeError
    async with asyncio.timeout(2):
        assert await follower == [later]
    noise.cancel()


async def test_live_events_are_thinned_but_the_last_one_always_arrives(events):
    received: list[LiveEvent] = []
    listener = asyncio.create_task(next_live(events, received))
    await asyncio.sleep(0.3)
    for number in range(200):
        for strand in ("a", "b"):
            await events.live("job_1", "draft", {"strand_id": strand, "text": number})
        await asyncio.sleep(0.001)
    await asyncio.sleep(0.4)
    listener.cancel()
    for strand in ("a", "b"):
        texts = [e.data["text"] for e in received if e.data["strand_id"] == strand]
        assert texts[-1] == 199
        assert texts == sorted(texts)
        assert len(texts) < 20
