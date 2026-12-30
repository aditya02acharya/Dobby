"""Whether a sentence helps: the same tasks with and without it, at the same cost."""

import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import select, update

from dobby.contract import DeliverableKind, Kept, KeptWrite, SpendPurpose, Trial
from dobby.core.errors import Conflict, Invalid
from dobby.learning.comparison import OUTPUT_TOKENS, Pair, Tally, _both
from dobby.learning.phrases import mentions
from dobby.learning.tasks import all_tasks
from dobby.learning.trials import TASKS, Trials, explain
from dobby.store.tables import SpendEntryRow, TrialRow
from tests.support.company import configure

from .conftest import BAD, GOOD


@pytest.fixture
def trials(services) -> Trials:
    return services.upkeep._trials


async def offered(services, people, text: str, **more) -> Kept:
    row = await services.kept.keep(KeptWrite(text=text, **more), people["Pat"])
    return await services.kept.offer(row.id, people["Pat"])


def trial_of(kept: Kept) -> Trial:
    assert kept.trial is not None
    return kept.trial


async def seen(services, person, kept: Kept) -> Kept:
    return next(each for each in await services.kept.visible(person) if each.id == kept.id)


async def tried(services, people, text: str) -> Kept:
    kept = await offered(services, people, text)
    assert trial_of(kept).status == "running"
    assert await services.upkeep._trials.run_due()
    return await seen(services, people["Olga"], kept)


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
    kept = await tried(services, people, text)
    trial = trial_of(kept)
    assert (trial.status, trial.conclusion, trial.cases) == ("done", conclusion, TASKS)
    assert trial.planned == TASKS
    assert trial.better + trial.worse + trial.same == TASKS
    assert trial.baseline_cost_usd > 0
    assert trial.candidate_cost_usd > trial.baseline_cost_usd, "the sentence is read as well"
    assert kept.offered, "only a person decides"
    assert not kept.everybody


async def test_both_sides_get_the_same_room_to_answer(services, people, school):
    await tried(services, people, GOOD)
    async with services.database.session() as session:
        entries = (await session.scalars(select(SpendEntryRow))).all()
    assert len(entries) == 2 * TASKS
    assert {entry.purpose for entry in entries} == {SpendPurpose.LEARNING}
    assert OUTPUT_TOKENS == 1_500


async def test_a_trial_goes_on_after_a_worker_died(services, people, school, clock, trials):
    kept = await offered(services, people, GOOD)
    done = [Pair(task.id, 0, 1).as_json() for task in all_tasks()[:3]]
    lease = services.clock.now() + timedelta(minutes=10)
    async with services.database.session() as session:
        await session.execute(update(TrialRow).values(results=done, lease_until=lease))
    assert not await trials.run_due(), "somebody else is at it"
    clock.advance(700)
    assert await trials.run_due()
    trial = trial_of(await seen(services, people["Olga"], kept))
    assert trial.conclusion == "better"
    async with services.database.session() as session:
        results = (await session.scalars(select(TrialRow.results))).one()
        calls = len((await session.scalars(select(SpendEntryRow))).all())
    names = [result["task"] for result in results]
    assert len(names) == len(set(names))
    assert calls == 2 * (len(names) - 3), "what was done is not paid for again"


async def test_a_trial_waits_minutes_and_not_an_hour_for_a_dead_worker(
    services, people, school, clock, trials
):
    kept = await offered(services, people, GOOD)
    assert await trials._claim(), "a worker takes it, and dies"
    assert not await trials.run_due(), "it may still be alive"
    clock.advance(180)
    assert await trials.run_due()
    assert trial_of(await seen(services, people["Olga"], kept)).cases == TASKS


async def test_a_living_worker_keeps_its_trial_however_long_a_call_takes(
    services, people, school, clock, trials
):
    await offered(services, people, GOOD)
    slow = Trials(
        services.database,
        services.events,
        clock,
        trials._comparison,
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
            assert await trials._claim() is None
    finally:
        holding.cancel()


async def _lease(services):
    async with services.database.session() as session:
        return await session.scalar(select(TrialRow.lease_until))


async def test_two_workers_at_one_trial_count_each_task_once(services, people, school, trials):
    kept = await offered(services, people, GOOD)
    async with services.database.session() as session:
        trial_id = await session.scalar(select(TrialRow.id))
    await asyncio.gather(trials._run(trial_id), trials._run(trial_id))
    trial = trial_of(await seen(services, people["Olga"], kept))
    assert (trial.status, trial.cases) == ("done", TASKS)
    async with services.database.session() as session:
        results = (await session.scalars(select(TrialRow.results))).one()
    assert len({result["task"] for result in results}) == TASKS


async def test_a_worker_that_is_stopped_leaves_the_trial_to_the_next(
    services, people, school, trials
):
    kept = await offered(services, people, GOOD)
    worker = asyncio.create_task(trials.run_due())
    async with asyncio.timeout(10):
        while not trial_of(await seen(services, people["Olga"], kept)).cases:
            await asyncio.sleep(0.01)
    worker.cancel()
    with pytest.raises(asyncio.CancelledError):
        await worker
    assert await trials.run_due(), "at once, and not when the lease ends"
    assert trial_of(await seen(services, people["Olga"], kept)).cases == TASKS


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


async def test_a_failed_trial_says_why_and_can_be_repeated(services, people, school, trials):
    await configure(services, people["Olga"], default_model=school + "broken")
    kept = await tried(services, people, GOOD)
    assert (trial_of(kept).status, trial_of(kept).conclusion) == ("failed", "")
    assert "broken" in trial_of(kept).explanation
    with pytest.raises(Conflict, match="tried first"):
        await services.kept.share(kept.id, people["Olga"])
    again = await services.kept.offer(kept.id, people["Pat"])
    assert trial_of(again).status == "running"


async def test_the_same_words_are_paid_for_once(services, people, school, trials):
    kept = await tried(services, people, GOOD)
    await services.kept.withdraw(kept.id, people["Pat"])
    again = await services.kept.offer(kept.id, people["Pat"])
    assert trial_of(again).status == "done"
    assert not await trials.run_due()


async def test_other_words_are_tried_again_and_on_other_tasks(services, people, school, trials):
    kept = await tried(services, people, GOOD)
    changed = await services.kept.change(kept.id, KeptWrite(text="Other words."), people["Pat"])
    assert (trial_of(changed).status, trial_of(changed).cases) == ("running", 0)
    assert await trials.run_due()
    async with services.database.session() as session:
        first, second = (await session.scalars(select(TrialRow.results))).all()
    assert len(second) == TASKS
    assert not {each["task"] for each in first} & {each["task"] for each in second}
    back = await services.kept.revert(kept.id, 1, people["Pat"])
    assert trial_of(back).conclusion == "better", "these words have been tried"


@pytest.mark.parametrize("meanwhile", ["changed", "forgotten", "taken back"])
async def test_what_nobody_waits_for_is_not_tried(services, people, school, trials, meanwhile):
    pat = people["Pat"]
    kept = await offered(services, people, GOOD)
    if meanwhile == "changed":
        await services.kept.change(kept.id, KeptWrite(text="Other words."), pat)
    elif meanwhile == "forgotten":
        await services.kept.forget(kept.id, pat)
    else:
        await services.kept.withdraw(kept.id, pat)
    await trials.run_due()
    async with services.database.session() as session:
        found = (await session.scalars(select(TrialRow).where(TrialRow.candidate == GOOD))).all()
        spent = (await session.scalars(select(SpendEntryRow))).all()
    assert [(trial.status, trial.cases) for trial in found] == (
        [] if meanwhile == "forgotten" else [("failed", 0)]
    )
    assert not spent


async def test_only_tasks_of_its_kind_of_work_are_used(services, people, school, trials):
    kinds = {task.kind for task in all_tasks()}
    kind = DeliverableKind(min(kinds))
    kept = await offered(services, people, GOOD, kinds=[kind])
    await trials.run_due()
    async with services.database.session() as session:
        results = (await session.scalars(select(TrialRow.results))).one()
    by_id = {task.id: task.kind for task in all_tasks()}
    assert {by_id[each["task"]] for each in results} == {kind}
    assert len(results) == trial_of(kept).planned


async def test_when_no_task_fits_it_says_so_and_an_owner_may_decide(services, people):
    without = next(kind for kind in DeliverableKind if kind not in {t.kind for t in all_tasks()})
    kept = await offered(services, people, "Name the photographer.", kinds=[without])
    assert (trial_of(kept).status, trial_of(kept).planned) == ("done", 0)
    assert "no tasks for this kind of work" in trial_of(kept).explanation
    shared = await services.kept.share(kept.id, people["Olga"])
    assert shared.everybody


async def test_a_trial_needs_a_model(services, people):
    with pytest.raises(Invalid, match="usual model"):
        await offered(services, people, GOOD)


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
