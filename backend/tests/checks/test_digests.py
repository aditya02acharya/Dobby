"""The one question to a model as a round ends, asked through the gateway."""

import io
from typing import Any
from unittest.mock import Mock

import pytest
from openpyxl import Workbook
from sqlalchemy import select

from dobby.contract import (
    AskAnswer,
    CommandStatus,
    DeliverableKind,
    EndedBy,
    JobStatus,
    RoundCreate,
)
from dobby.store.tables import CheckRow, CommandRow, JobRow

from .reviewer import ScriptedReviewer, nothing_to_say, reject
from .world import World

WORK = "The hall opens in autumn 2031, as the company wrote.\n"
QUESTION = "May the date stay as open as this?"


def a_question(_: str = "") -> dict[str, Any]:
    ready = {"act": "change", "replaces": "autumn 2031"}
    return nothing_to_say("") | {
        "asks": [
            {
                "causes": ["F1"],
                "question": QUESTION,
                "look_for": "Nothing gives a month.",
                "where": ["autumn 2031"],
                "answers": [
                    {
                        "label": "Say that no month is known",
                        "follows": "The reader knows it.",
                        "does": "Say so.",
                        "says": "in autumn 2031, with no month given",
                    }
                    | ready,
                    {
                        "label": "Leave the date out",
                        "follows": "No date stands there.",
                        "does": "Remove the date.",
                    }
                    | ready,
                    {"label": "It may", "follows": "Nothing changes.", "act": "settle"},
                ],
            }
        ]
    }


@pytest.fixture
async def failed(world: World, reviewer: ScriptedReviewer) -> World:
    reviewer.clause = lambda *_: reject("No month is given.", "The hall opens in autumn 2031")
    await world.job(clauses=["Gives the opening date"])
    await world.deliver(WORK, filename="hall.txt")
    await world.run()
    return world


async def _ends(world: World):
    made = await world.services.digests.make(world.job_id, EndedBy.HANDED_IN)
    return made, await world.gate.decide(world.job_id, made=made)


def _asked(reviewer: ScriptedReviewer) -> list[str]:
    return [each for each in reviewer.shown if "A piece of work has ended." in each]


async def test_the_words_of_the_model_reach_the_outcome(
    failed: World, reviewer: ScriptedReviewer
) -> None:
    reviewer.digest = a_question
    _, outcome = await _ends(failed)
    assert [each.text for each in outcome.digest.asks] == [QUESTION]
    [asked] = _asked(reviewer)
    assert "No month is given." in asked
    assert WORK.strip() in asked


async def test_it_is_told_once_what_does_not_stand(
    failed: World, reviewer: ScriptedReviewer
) -> None:
    wrong = a_question()
    wrong["asks"][0]["look_for"] = "It costs 999 euros."
    reviewer.digest = lambda text: a_question() if "does not stand yet" in text else wrong
    _, outcome = await _ends(failed)
    assert [each.text for each in outcome.digest.asks] == [QUESTION]
    assert len(_asked(reviewer)) == 2
    reviewer.digest = lambda _: wrong
    _, outcome = await _ends(failed)
    assert len(_asked(reviewer)) == 4, "and never a third time"
    assert "999" not in outcome.model_dump_json()
    assert outcome.digest.asks or outcome.digest.still_to_do


async def test_without_a_model_code_writes_all_of_it(
    failed: World, reviewer: ScriptedReviewer
) -> None:
    reviewer.failure = RuntimeError("It is down.")
    made, outcome = await _ends(failed)
    assert made is None
    assert outcome.status == JobStatus.PARTIAL
    assert outcome.digest.asks or outcome.digest.still_to_do


async def test_words_about_other_findings_are_not_used(
    failed: World, reviewer: ScriptedReviewer
) -> None:
    """Something changed between the question to the model and the end."""
    reviewer.digest = a_question
    made = await failed.services.digests.make(failed.job_id, EndedBy.HANDED_IN)
    row = (await failed.checks.list(failed.job_id))[0]
    for each in await failed.checks.list(failed.job_id):
        if each.clause_id:
            row = each
    await failed.change(CheckRow, row.id, summary="The hall is not named.")
    outcome = await failed.gate.decide(failed.job_id, made=made)
    assert QUESTION not in outcome.model_dump_json()
    assert outcome.digest.asks or outcome.digest.still_to_do


async def test_to_decide_again_asks_no_model(failed: World, reviewer: ScriptedReviewer) -> None:
    reviewer.digest = a_question
    await _ends(failed)
    before = len(reviewer.requests)
    outcome = await failed.gate.reconsider(failed.job_id)
    assert len(reviewer.requests) == before
    assert outcome
    assert [each.text for each in outcome.digest.asks] == [QUESTION]


async def test_short_work_that_is_complete_costs_no_question(
    world: World, reviewer: ScriptedReviewer
) -> None:
    await world.job(clauses=["Gives the opening date"])
    await world.deliver(WORK, filename="hall.txt")
    await world.run()
    made, outcome = await _ends(world)
    assert (made, outcome.status) == (None, JobStatus.COMPLETE)
    assert not _asked(reviewer)


async def test_a_fault_of_ours_does_not_keep_a_job_from_ending(
    failed: World, reviewer: ScriptedReviewer, monkeypatch: pytest.MonkeyPatch
) -> None:
    reviewer.digest = a_question
    monkeypatch.setattr("dobby.checks.digest.excerpt", Mock(side_effect=ZeroDivisionError))
    made, outcome = await _ends(failed)
    assert (made, outcome.status) == (None, JobStatus.PARTIAL)
    assert outcome.digest.asks or outcome.digest.still_to_do


async def test_a_change_that_was_decided_and_not_made_is_not_put_to_a_model(
    failed: World, reviewer: ScriptedReviewer
) -> None:
    reviewer.digest = a_question
    _, outcome = await _ends(failed)
    [question] = outcome.digest.asks
    services = failed.services
    wanted = AskAnswer(answer=1)
    await services.answers.answer(failed.job_id, question.id, wanted, failed.owner)
    await services.answers.start(failed.job_id, RoundCreate(), failed.owner)
    async with services.database.session() as session:
        for command in await session.scalars(select(CommandRow)):
            command.status = CommandStatus.APPLIED
            command.seen_at_step = command.applied_at_step = 1
    await failed.change(JobRow, failed.job_id, status=JobStatus.RUNNING)
    await failed.run()
    shown = len(_asked(reviewer))
    _, outcome = await _ends(failed)
    assert not outcome.digest.asks
    assert any(question.answers[1].label in each.does for each in outcome.digest.still_to_do)
    assert len(_asked(reviewer)) == shown


async def test_a_model_sees_a_workbook_and_can_point_into_it(
    world: World, reviewer: ScriptedReviewer
) -> None:
    book, out = Workbook(), io.BytesIO()
    book.active.title = "Costs"
    book.active.append(["Coach", 410])
    book.save(out)
    reviewer.clause = lambda *_: reject("No date is given.", "Costs!B1")
    asked = a_question()
    asked["asks"][0] |= {"where": ["Costs!B1"], "look_for": "It says 410."}
    for each in asked["asks"][0]["answers"]:
        each.pop("replaces", None)
        each.pop("says", None)
    reviewer.digest = lambda _: asked
    await world.job(clauses=["Gives the opening date"])
    await world.deliver(out.getvalue(), filename="costs.xlsx", kind=DeliverableKind.SPREADSHEET)
    await world.run()
    _, outcome = await _ends(world)
    [question] = [each for each in outcome.digest.asks if each.text == QUESTION]
    assert [(each.kind, each.cells) for each in question.spots] == [("cells", "Costs!B1")]
    assert "Costs!B1: 410" in _asked(reviewer)[0]
