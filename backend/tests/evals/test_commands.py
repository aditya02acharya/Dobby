"""The commands, from the cases to the wording in use, with real calls to a scripted model."""

from dataclasses import replace
from decimal import Decimal

import pytest
from sqlalchemy import select

from dobby.contract import PromptVersion, SpendPurpose
from dobby.core.errors import Invalid, NotFound
from dobby.prompts.files import shipped
from dobby.store.tables import PromptVersionRow, SpendEntryRow, TrialRow
from evals import candidates, commands, results
from evals.cases import Split, load

from .conftest import RULE

NAME = "support_review"


def cases_in(*splits: Split) -> int:
    return sum(case.split in splits for case in load(NAME))


def improved(folder, extra: str = RULE):
    original = shipped()[NAME]
    body = original.body.replace("\n=== user ===", f"\n- {extra}\n\n=== user ===", 1)
    return candidates.write(original.with_body(body, candidates.version_of(body)), folder)


async def test_a_run_is_graded_saved_and_paid_for(evaluated, order, heard):
    await commands.run_cases(evaluated, order, heard.append, splits=[Split.DEV])
    [path] = order.folder.iterdir()
    run = results.load(path)
    assert (run.prompt, run.version) == (NAME, shipped()[NAME].version)
    assert len(run.results) == cases_in(Split.DEV)
    assert 0 < run.score < 1
    assert not any(result.error for result in run.results)
    wrong = next(result for result in run.results if not result.passed)
    assert wrong.answer["verdict"] == "supported"
    assert "The verdict should be" in wrong.feedback

    report = "\n".join(heard)
    assert "What went wrong" not in report, "dev cases stay unseen by whoever writes prompts"
    assert "in dev went wrong" in report
    assert wrong.case not in report
    assert wrong.case in results.describe(run, detailed=[Split.DEV])
    assert f"Cost: ${run.cost.usd:.4f}" in report
    async with evaluated.database.session() as session:
        spent = (await session.scalars(select(SpendEntryRow))).all()
    assert len(spent) >= cases_in(Split.DEV)
    assert {entry.purpose for entry in spent} == {SpendPurpose.LEARNING}
    assert sum(entry.actual_usd for entry in spent) == run.cost.usd > 0


async def test_two_wordings_are_compared_case_by_case(evaluated, order, heard, tmp_path):
    await commands.run_cases(
        evaluated, order, heard.append, splits=[Split.TRAIN], candidate=improved(tmp_path)
    )
    assert "0 worse" in heard[-1]
    assert heard[-1].startswith("train:")
    assert evaluated.prompts.current(NAME) == shipped()[NAME], "comparing changes nothing"


async def test_a_better_wording_is_put_in_use_and_taken_back(evaluated, order, heard, tmp_path):
    path = improved(tmp_path)
    assert await commands.promote(evaluated, order, heard.append, candidate=path, every_model=False)
    model = (await evaluated.models.find("judge"))[0].ref
    in_use = evaluated.prompts.current(NAME, model=model)
    assert RULE in in_use.system
    assert evaluated.prompts.current(NAME) == shipped()[NAME], "other models keep theirs"
    async with evaluated.database.session() as session:
        [trial] = (await session.scalars(select(TrialRow))).all()
        [version] = (await session.scalars(select(PromptVersionRow))).all()
    assert trial.subject == f"prompt:{NAME}@{in_use.version}"
    assert (trial.conclusion, trial.worse) == ("better", 0)
    assert trial.cases == cases_in(Split.DEV, Split.HELD_OUT)
    assert version.score == 1 > version.baseline_score

    await commands.roll_back(evaluated, NAME, heard.append, model="Mock/test/judge", version="")
    assert evaluated.prompts.current(NAME, model=model) == shipped()[NAME]
    # The same words can be put in use again.
    assert await commands.promote(evaluated, order, heard.append, candidate=path, every_model=True)
    assert RULE in evaluated.prompts.current(NAME).system


async def test_a_model_with_its_own_version_keeps_it_and_this_is_said(
    evaluated, order, heard, tmp_path
):
    first = improved(tmp_path, "Be kind.")
    other = candidates.read(first, NAME)
    model = (await evaluated.models.find("judge"))[0].ref
    await evaluated.prompts.save(
        PromptVersion(
            name=NAME, version=other.version, active=False, origin="person", text=other.body,
            model=model, created_at=evaluated.clock.now(),
        )
    )  # fmt: skip
    await evaluated.prompts.activate(NAME, other.version, model=model, by="Ann")
    better = improved(tmp_path)
    assert await commands.promote(
        evaluated, order, heard.append, candidate=better, every_model=True
    )
    assert f"stays with {other.version}" in heard[-1]


async def test_a_wording_that_is_not_better_is_only_recorded(evaluated, order, heard, tmp_path):
    path = improved(tmp_path, "Be kind.")
    assert not await commands.promote(
        evaluated, order, heard.append, candidate=path, every_model=True
    )
    assert "not better on the dev cases" in heard[-1]
    assert evaluated.prompts.current(NAME) == shipped()[NAME]
    async with evaluated.database.session() as session:
        [trial] = (await session.scalars(select(TrialRow))).all()
        assert (await session.scalars(select(PromptVersionRow))).all() == []
    assert trial.conclusion == "insufficient evidence"


async def test_a_gateway_that_fails_is_not_held_against_the_prompt(evaluated, order, heard):
    broken = replace(order, model="Mock/test/broken")
    await commands.run_cases(evaluated, broken, heard.append, splits=[Split.HELD_OUT])
    run = results.load(next(order.folder.iterdir()))
    assert all("broken" in result.error for result in run.results)
    assert run.graded == []
    assert f"{cases_in(Split.HELD_OUT)} cases got no answer" in "\n".join(heard)


async def test_a_run_stops_at_its_spending_cap(evaluated, order, heard):
    little = replace(order, most_usd=Decimal("0.002"))
    await commands.run_cases(evaluated, little, heard.append, splits=list(Split))
    run = results.load(next(order.folder.iterdir()))
    answered, stopped = run.graded, [result for result in run.results if result.error]
    assert answered
    assert stopped
    assert all("--max-usd" in result.error for result in stopped)
    assert Decimal("0.002") <= run.cost.usd < Decimal("0.01")


async def test_mistakes_are_named_before_anything_is_asked(evaluated, order, heard, tmp_path):
    with pytest.raises(NotFound, match="Mock/test/judge"):
        await commands.run_cases(
            evaluated, replace(order, model="nobody"), heard.append, splits=[Split.DEV]
        )
    with pytest.raises(Invalid, match="same words"):
        await commands.run_cases(
            evaluated,
            order,
            heard.append,
            splits=[Split.DEV],
            candidate=candidates.write(shipped()[NAME], tmp_path),
        )
    with pytest.raises(Invalid, match="not of support_review"):
        await commands.run_cases(
            evaluated,
            order,
            heard.append,
            splits=[Split.DEV],
            candidate=candidates.write(shipped()["sceptic"], tmp_path),
        )
    assert heard == []
