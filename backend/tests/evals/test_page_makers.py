"""Telling a person whether their model may make pages, and what that rests on."""

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from evals import commands, results
from evals.answers import ChosenForm
from evals.cases import load
from evals.grading import Grade
from evals.page_makers import MEASURED_BY, judge
from evals.runner import Result, Run
from evals.suites import suite_for

from .conftest import program_for, true_answer

AT = datetime(2027, 1, 1, tzinfo=UTC)


def answered(wrong: dict[str, dict], lost: int = 0) -> list:
    """Every case of each suite answered rightly, except for what `wrong` changes in `form`."""
    asked = []
    for name in MEASURED_BY:
        suite, given = suite_for(name), []
        for case in suite.cases:
            if name == "form":
                said = true_answer(case) | wrong.get(case.id, {})
                grade = suite.grade(case, ChosenForm.model_validate(said))
            else:
                said = program_for(case)
                grade = suite.grade(case, said)
            given.append(Result.of(case, grade, said))
        given[:lost] = [replace(each, error="The gateway was down.") for each in given[:lost]]
        asked.append((suite.cases, Run(name, "v", "m", given, AT)))
    return asked


def changed(number: int, *, of: str, **said) -> dict[str, dict]:
    """The first cases for which `of` is the only form that serves, answered differently."""
    fitting = [case.id for case in load("form") if case.expect["form"] == [of]]
    return dict.fromkeys(fitting[:number], said)


def test_a_model_that_is_right_may_make_pages():
    verdict = judge(answered({}))
    assert [measure.wrong for measure in verdict.measures] == [0, 0, 0, 0]
    assert [measure.total for measure in verdict.measures] == [60, 22, 36, 20]
    assert verdict.may_make_pages is True


@pytest.mark.parametrize(
    ("wrong", "index", "may"),
    [
        (changed(6, of="page", later=[]), 0, True),  # one in ten is still allowed
        (changed(7, of="page", later=[]), 0, False),
        (changed(2, of="words", form="page"), 1, True),
        (changed(3, of="words", form="page"), 1, False),
        (changed(3, of="drawing", form="words"), 2, True),
        (changed(4, of="drawing", form="words"), 2, False),
        (changed(4, of="page", form="sheet"), 2, False),
    ],
)
def test_each_measure_has_a_limit_of_its_own(wrong, index, may):
    verdict = judge(answered(wrong))
    assert [n for n, measure in enumerate(verdict.measures) if measure.wrong] == [index]
    assert verdict.measures[index].wrong == len(wrong)
    assert verdict.may_make_pages is may


def test_what_was_not_answered_is_neither_right_nor_wrong():
    assert judge(answered({}, lost=1)).may_make_pages is None
    assert judge(answered(changed(13, of="page", later=[]), lost=1)).may_make_pages is False


def test_an_answer_that_cannot_be_read_is_not_true():
    asked = answered({})
    cases, run = asked[0]
    unread = Result.of(cases[0], Grade(0.0, passed=False), "Sorry, I cannot.")
    asked[0] = (cases, replace(run, results=[unread, *run.results[1:]]))
    assert [measure.wrong for measure in judge(asked).measures] == [1, 0, 0, 0]


async def test_the_command_says_what_to_set_and_changes_nothing(evaluated, order, heard):
    good = replace(order, prompt="form", model="Mock/test/maker")
    before = await evaluated.models.find("maker")
    assert await commands.pages(evaluated, good, heard.append) is True
    assert "may make pages and drawings. Say so under Setup, Models" in heard[-1]
    assert await evaluated.models.find("maker") == before
    saved = [results.load(path) for path in order.folder.iterdir()]
    assert {run.prompt for run in saved} == set(MEASURED_BY)
    assert all(result.passed for run in saved for result in run.results)

    careless = replace(good, model="Mock/test/careless-maker")
    assert await commands.pages(evaluated, careless, heard.append) is False
    assert "should not make pages" in heard[-1]
    assert "Somebody would act wrongly on it: 60 of 60" in "\n".join(heard)


async def test_the_command_says_when_the_money_ran_out(evaluated, order, heard):
    little = replace(order, prompt="form", model="Mock/test/maker", most_usd=Decimal("0.002"))
    assert await commands.pages(evaluated, little, heard.append) is None
    assert "--max-usd" in heard[-1]
