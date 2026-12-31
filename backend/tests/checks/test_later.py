"""What a person said after the request, as the last check asks about it."""

import re
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select

from dobby.checks.later import requirement_words
from dobby.contract import (
    CheckStatus,
    ClauseOrigin,
    CommandKind,
    CommandStatus,
    CommandTiming,
)
from dobby.store.tables import ClauseRow, CommandRow, JobRow, RoundRow
from tests.support.rows import MOMENT

from .reviewer import ScriptedReviewer, approve, reject
from .world import World

PASSED, FAILED = CheckStatus.PASSED, CheckStatus.FAILED


def clause(text: str, **more: Any) -> ClauseRow:
    values: dict[str, Any] = {"origin": ClauseOrigin.READ, "changed_by": []} | more
    return ClauseRow(job_id="job_1", number=1, text=text, **values)


def test_a_line_that_nobody_confirmed_comes_with_the_words_it_was_read_from() -> None:
    read: dict[str, Any] = {"words": "also list the depots", "command_id": "cmd_1"}
    guessed = clause("Lists each depot with its address", origin=ClauseOrigin.ASSUMED, **read)
    assert requirement_words(guessed) == (
        "Lists each depot with its address\n"
        "The person said “also list the depots”, and this is how they were read."
    )
    guessed.origin = ClauseOrigin.CONFIRMED
    assert requirement_words(guessed) == "Lists each depot with its address"
    guessed.changed_by = [{"command_id": "cmd_2", "words": "only the two big ones"}]
    assert requirement_words(guessed).endswith(
        "The person said later, and this counts more: “only the two big ones”"
    )
    same = clause("Also list the depots.", origin=ClauseOrigin.ASSUMED, **read)
    assert requirement_words(same) == "Also list the depots."


async def _said(world: World, *texts: str, **more: Any) -> None:
    values: dict[str, Any] = {"status": CommandStatus.APPLIED, "round": 1} | more
    await world.add(
        *(
            CommandRow(
                job_id=world.job_id,
                number=number,
                kind=CommandKind.REVISE,
                timing=CommandTiming.AFTER_STEP,
                text=text,
                by="Ann",
                at=MOMENT + timedelta(minutes=number),
                seen_at_step=1,
                **values,
            )
            for number, text in enumerate(texts, 1)
        )
    )


async def test_sixty_instructions_are_asked_about_ten_at_a_time(
    world: World, reviewer: ScriptedReviewer
) -> None:
    await world.job("Describe the fleet.", ["Describes the fleet"], round=2)
    await _said(world, *(f"Name the driver of bus number {n}." for n in range(1, 61)))
    await world.deliver("The fleet has 60 buses, and each of them has a driver of its own.\n")
    assert (await world.run())["request_answered"].status == PASSED
    asked = [
        re.findall(
            r"bus number (\d+)\.$", each.partition("Requirement: The result does")[2], re.MULTILINE
        )
        for each in reviewer.shown
        if "Requirement: The result does everything" in each
    ]
    assert max(map(len, asked)) == 10
    assert sorted(int(n) for each in asked for n in each) == list(range(1, 61))

    reviewer.requests.clear()
    await world.deliver("The fleet has 60 buses, and nobody knows who drives which of them.\n")
    refused = "The result does everything that the person said after their request."
    reviewer.clause = lambda wanted, content: (
        reject("It names no driver.") if wanted == refused else approve(wanted, content)
    )
    check = (await world.run())["request_answered"]
    assert (check.status, check.summary) == (FAILED, "It names no driver.")


async def test_a_question_about_old_instructions_shows_what_changed_them_later(
    world: World, reviewer: ScriptedReviewer
) -> None:
    """Else "in French" fails for ever after "in German after all", and a repair undoes that."""
    await world.job("Describe the fleet.", ["Describes the fleet"], round=3)
    more = [f"Name the driver of bus number {n}." for n in range(1, 11)]
    await _said(world, "Write it in French.", *more, "Write it in German after all.")
    await world.deliver("Die Flotte hat 60 Busse, und jeder davon hat einen eigenen Fahrer.\n")
    await world.run()
    first, second = [each for each in reviewer.shown if "The result does everything" in each]
    since = "Write it in German after all. (Judged elsewhere; here only for what it changes.)"
    assert first.index("instruction: Write it in French.\n") < first.index(since)
    assert "Where two disagree, the later one counts" in first
    assert "Write it in French" not in second
    assert "Write it in German after all.\n" in f"{second}\n"


async def test_what_the_lines_stand_for_is_judged_with_the_lines(
    world: World, reviewer: ScriptedReviewer
) -> None:
    await world.job("Describe the fleet.", ["Describes the fleet"], round=2)
    await _said(world, "List the depots.", "Write it in French.")
    async with world.services.database.session() as session:
        first, _ = [each.id for each in await session.scalars(_commands(world.job_id))]
    await world.add(
        ClauseRow(
            job_id=world.job_id, number=2, text="Lists the depots", words="List the depots",
            origin=ClauseOrigin.CONFIRMED, command_id=first,
        )
    )  # fmt: skip
    await world.deliver("The fleet has 60 buses, and each of them has a driver of its own.\n")
    await world.run()
    [whole] = [each for each in reviewer.shown if "everything this request asks for" in each]
    assert "Later instruction: Write it in French." in whole
    assert "Later instruction: List the depots. (Judged elsewhere" in whole


def _commands(job_id: str) -> Any:
    return select(CommandRow).where(CommandRow.job_id == job_id).order_by(CommandRow.number)


async def test_the_reviewer_reads_the_content_before_the_requirement(
    world: World, reviewer: ScriptedReviewer
) -> None:
    """So that a gateway can keep the long part, which is the same for each line."""
    await world.job(clauses=["Names a price", "Names a supplier"])
    await world.deliver("The first supplier asks for 140 euros per unit, which is less.\n")
    await world.run()
    asked = [each for each in reviewer.shown if "Requirement: Names" in each]
    assert len({each.partition("Requirement: ")[0] for each in asked}) == 1
    assert all("</content>" in each.partition("Requirement: ")[0] for each in asked)


# --- sources ------------------------------------------------------------------------------------


async def test_a_site_that_is_ruled_out_later_counts_only_where_it_is_cited(world: World) -> None:
    await world.job(clauses=["Gives the price"])
    source = await world.source("The price is 140 euros per unit.")
    await world.source("The price is 150 euros per unit.", title="Rumour")
    await world.deliver("The price was looked up for you.\n")
    await world.change(JobRow, world.job_id, limits={"blocked_domains": ["example.com"]})
    check = (await world.run())["sources_allowed"]
    assert check.status == PASSED
    assert check.summary == (
        "2 pages were opened before you ruled them out. Nothing rests on them."
    )
    await world.claim("A unit costs 140 euros.", source, "The price is 140 euros per unit")
    check = (await world.run())["sources_allowed"]
    assert check.status == FAILED
    assert "Source 1, “Offer”" in check.summary
    assert "Rumour" not in check.proofs[0].content


@pytest.mark.parametrize(("days_later", "status"), [(0, PASSED), (20, FAILED)])
async def test_the_age_of_a_source_is_counted_from_the_start_of_the_round(
    world: World, days_later: int, status: CheckStatus
) -> None:
    await world.job(clauses=["Gives the price"], limits={"freshness_days": 30}, created_at=MOMENT)
    source = await world.source(
        "The price is 140 euros per unit.", published_at=MOMENT - timedelta(days=15)
    )
    await world.claim("A unit costs 140 euros.", source, "The price is 140 euros per unit")
    await world.deliver("A unit costs 140 euros.[^c1]\n")
    opened = MOMENT + timedelta(days=days_later)
    if not days_later:
        assert (await world.run())["sources_allowed"].status == PASSED
    await world.change(JobRow, world.job_id, round=2)
    await world.add(RoundRow(job_id=world.job_id, number=2, by="Ann", opened_at=opened, model="m"))
    assert (await world.run())["sources_allowed"].status == status
