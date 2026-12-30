"""Whether a lesson helps: the same tasks with and without it, at the same cost."""

import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from dobby.contract import MemoryKind, MemoryStatus, MemoryWrite, SpendPurpose
from dobby.core.errors import Conflict, Invalid, NotFound
from dobby.learning.comparison import OUTPUT_TOKENS, Pair, Tally, _both
from dobby.learning.phrases import mentions
from dobby.learning.tasks import all_tasks
from dobby.learning.trials import TASKS, Trials, explain
from dobby.store.tables import SpendEntryRow, TrialRow
from tests.support.company import configure

from .conftest import BAD, GOOD


async def candidate(services, people, text: str):
    write = MemoryWrite(
        kind=MemoryKind.METHOD, text=text, applies_to="comparison", status=MemoryStatus.CANDIDATE
    )
    return await services.memories.add(write, people["Pat"])


async def tried(services, people, text: str):
    memory = await candidate(services, people, text)
    queued = await services.trials.start(memory.id, people["Ann"])
    assert queued.trial.status == "running"
    assert await services.trials.run_due()
    return await services.memories.get(memory.id, people["Ann"])


@pytest.mark.parametrize(
    ("model", "text", "conclusion"),
    [
        ("pupil", GOOD, "better"),
        ("expert", BAD, "worse"),
        ("pupil", "Write short sentences.", "insufficient evidence"),
        ("expert", GOOD, "insufficient evidence"),
    ],
)
async def test_a_trial_says_what_it_can_show(services, people, school, model, text, conclusion):
    await configure(services, people["Olga"], default_model=school + model)
    memory = await tried(services, people, text)
    trial = memory.trial
    assert (trial.status, trial.conclusion, trial.cases) == ("done", conclusion, TASKS)
    assert trial.planned == TASKS
    assert trial.better + trial.worse + trial.same == TASKS
    assert trial.baseline_cost_usd > 0
    assert trial.candidate_cost_usd > trial.baseline_cost_usd, "advice is longer to read"
    assert memory.status == MemoryStatus.CANDIDATE, "only a person puts it in use"


async def test_both_sides_get_the_same_room_to_answer(services, people, school):
    await tried(services, people, GOOD)
    async with services.database.session() as session:
        entries = (await session.scalars(select(SpendEntryRow))).all()
    assert len(entries) == 2 * TASKS
    assert {entry.purpose for entry in entries} == {SpendPurpose.LEARNING}
    assert OUTPUT_TOKENS == 1_500


async def test_a_trial_goes_on_after_a_worker_died(services, people, school, clock):
    memory = await candidate(services, people, GOOD)
    await services.trials.start(memory.id, people["Ann"])
    done = [Pair(task.id, 0, 1).as_json() for task in all_tasks()[:3]]
    lease = services.clock.now() + timedelta(minutes=10)
    async with services.database.session() as session:
        await session.execute(update(TrialRow).values(results=done, lease_until=lease))
    assert not await services.trials.run_due(), "somebody else is at it"
    clock.advance(700)
    assert await services.trials.run_due()
    trial = (await services.memories.get(memory.id, people["Ann"])).trial
    assert trial.conclusion == "better"
    async with services.database.session() as session:
        results = (await session.scalars(select(TrialRow.results))).one()
        calls = len((await session.scalars(select(SpendEntryRow))).all())
    names = [result["task"] for result in results]
    assert len(names) == len(set(names))
    assert calls == 2 * (len(names) - 3), "what was done is not paid for again"


async def test_a_trial_waits_minutes_and_not_an_hour_for_a_dead_worker(
    services, people, school, clock
):
    memory = await candidate(services, people, GOOD)
    await services.trials.start(memory.id, people["Ann"])
    assert await services.trials._claim(), "a worker takes it, and dies"
    assert not await services.trials.run_due(), "it may still be alive"
    clock.advance(180)
    assert await services.trials.run_due()
    assert (await services.memories.get(memory.id, people["Ann"])).trial.cases == TASKS


async def test_a_living_worker_keeps_its_trial_however_long_a_call_takes(
    services, people, school, clock
):
    memory = await candidate(services, people, GOOD)
    await services.trials.start(memory.id, people["Ann"])
    slow = Trials(
        services.database,
        services.events,
        clock,
        services.preferences,
        services.memories,
        services.trials._comparison,
        renew_every=0.01,
    )
    trial_id = await slow._claim()
    assert trial_id
    holding = asyncio.create_task(slow._hold(trial_id))
    try:
        for _ in range(6):  # ten minutes pass in one long call
            clock.advance(100)
            async with asyncio.timeout(10):
                while await _lease(services) <= clock.now() + timedelta(seconds=60):
                    await asyncio.sleep(0.01)
            assert await services.trials._claim() is None
    finally:
        holding.cancel()


async def _lease(services):
    async with services.database.session() as session:
        return await session.scalar(select(TrialRow.lease_until))


async def test_two_workers_at_one_trial_count_each_task_once(services, people, school):
    memory = await candidate(services, people, GOOD)
    await services.trials.start(memory.id, people["Ann"])
    async with services.database.session() as session:
        trial_id = await session.scalar(select(TrialRow.id))
    await asyncio.gather(services.trials._run(trial_id), services.trials._run(trial_id))
    trial = (await services.memories.get(memory.id, people["Ann"])).trial
    assert (trial.status, trial.cases) == ("done", TASKS)
    async with services.database.session() as session:
        results = (await session.scalars(select(TrialRow.results))).one()
    assert len({result["task"] for result in results}) == TASKS


async def test_a_worker_that_is_stopped_leaves_the_trial_to_the_next(services, people, school):
    memory = await candidate(services, people, GOOD)
    await services.trials.start(memory.id, people["Ann"])
    worker = asyncio.create_task(services.trials.run_due())
    async with asyncio.timeout(10):
        while not (await services.memories.get(memory.id, people["Ann"])).trial.cases:
            await asyncio.sleep(0.01)
    worker.cancel()
    with pytest.raises(asyncio.CancelledError):
        await worker
    assert await services.trials.run_due(), "at once, and not when the lease ends"
    assert (await services.memories.get(memory.id, people["Ann"])).trial.cases == TASKS


async def test_when_one_side_fails_the_other_is_stopped():
    stopped = asyncio.Event()

    async def fails():
        await asyncio.sleep(0)
        raise Conflict("Broken.")

    async def goes_on():
        try:
            await asyncio.sleep(60)
        finally:
            stopped.set()

    with pytest.raises(Conflict):
        await _both(fails(), goes_on())
    assert stopped.is_set()


async def test_a_failed_trial_says_why_and_can_be_repeated(services, people, school):
    await configure(services, people["Olga"], default_model=school + "broken")
    memory = await tried(services, people, GOOD)
    assert (memory.trial.status, memory.trial.conclusion) == ("failed", "")
    assert "broken" in memory.trial.explanation
    await services.trials.start(memory.id, people["Ann"])


async def test_a_lesson_never_meets_the_same_task_twice(services, people, school):
    memory = await tried(services, people, GOOD)
    await services.trials.start(memory.id, people["Ann"])
    with pytest.raises(Conflict, match="already"):
        await services.trials.start(memory.id, people["Ann"])
    await services.trials.run_due()
    async with services.database.session() as session:
        first, second = (await session.scalars(select(TrialRow.results))).all()
    assert not {each["task"] for each in first} & {each["task"] for each in second}
    with pytest.raises(Conflict, match="every task"):
        await services.trials.start(memory.id, people["Ann"])


async def test_other_words_have_not_been_tried(services, people, school):
    memory = await tried(services, people, GOOD)
    write = MemoryWrite(kind=MemoryKind.METHOD, text="Other words.", applies_to="comparison")
    assert (await services.memories.change(memory.id, write, people["Pat"])).trial is None
    back = await services.memories.revert(memory.id, 1, people["Pat"])
    assert back.trial.conclusion == "better"


async def test_a_lesson_that_changes_meanwhile_is_not_judged(services, people, school):
    memory = await candidate(services, people, GOOD)
    await services.trials.start(memory.id, people["Ann"])
    write = MemoryWrite(kind=MemoryKind.METHOD, text="Other words.", applies_to="comparison")
    await services.memories.change(memory.id, write, people["Pat"])
    await services.trials.run_due()
    async with services.database.session() as session:
        [trial] = (await session.scalars(select(TrialRow))).all()
    assert (trial.status, trial.cases) == ("failed", 0)


async def test_what_cannot_be_tried(services, people):
    ann = people["Ann"]
    memory = await candidate(services, people, GOOD)
    with pytest.raises(Invalid, match="default model"):
        await services.trials.start(memory.id, ann)
    fact = await services.memories.add(
        MemoryWrite(kind=MemoryKind.PERSONAL, text="I live in Leeds."), ann
    )
    with pytest.raises(Invalid, match="personal fact"):
        await services.trials.start(fact.id, ann)
    with pytest.raises(NotFound):
        await services.trials.start(fact.id, people["Max"])


def test_a_small_difference_is_called_chance():
    pairs = [Pair("a", 0, 1), Pair("b", 0, 1), Pair("c", 1, 0, "", "It lacks: 5."), Pair("d", 1, 1)]
    assert Tally.of(pairs) == Tally(2, 1, 1)
    said = explain(pairs, 2)
    assert "2 went better and 1 went worse" in said
    assert "chance" in said
    assert "It lacks: 5." in said
    assert "cost of 2 calls is not known" in said


@pytest.mark.parametrize("task", all_tasks(), ids=lambda task: task.id)
def test_the_tasks_can_be_answered(task):
    right = ". ".join(group[0] for group in task.must)
    assert task.grade(right) == (1, "")
    assert task.grade("I cannot say.")[0] < 1
    assert not any(mentions(right, wrong) for wrong in task.must_not)
