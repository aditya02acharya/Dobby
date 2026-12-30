from dataclasses import replace
from decimal import Decimal

import pytest
from sqlalchemy import select

from dobby.store.tables import MemoryRow, TrialRow
from evals import commands
from evals.asking import CapReached


async def test_an_improver_is_measured_by_its_lessons_on_the_same_problems(evaluated, order, heard):
    learn = replace(order, prompt="learn", model="Mock/test/learner")
    for _ in range(2):
        await commands.improver(evaluated, learn, heard.append, candidate=None, tasks=3)
    async with evaluated.database.session() as session:
        trials = (await session.scalars(select(TrialRow))).all()
        assert (await session.scalars(select(MemoryRow))).all() == [], "nothing is remembered"
    assert len(trials) >= 5
    assert len({trial.subject for trial in trials}) == len(trials), "each problem counts once"
    tried = [trial for trial in trials if trial.cases]
    assert tried
    assert all(trial.cases == 3 for trial in tried)
    assert "It proposed nothing that could be kept." in {trial.explanation for trial in trials}
    [improver] = (await evaluated.learning_reports.current()).improver
    assert improver.total == len(trials)
    assert not improver.enough


async def test_the_tasks_stop_at_the_spending_cap(evaluated, order, heard):
    little = replace(order, prompt="learn", model="Mock/test/learner", most_usd=Decimal("0.004"))
    with pytest.raises(CapReached):
        await commands.improver(evaluated, little, heard.append, candidate=None, tasks=12)


async def test_a_record_without_a_usable_answer_does_not_end_the_run(evaluated, order, heard):
    judge = replace(order, prompt="learn", model="Mock/test/judge")  # answers in another form
    await commands.improver(evaluated, judge, heard.append, candidate=None, tasks=1)
    assert len(heard) >= 5
    assert all("nothing that could be kept" in line for line in heard)
