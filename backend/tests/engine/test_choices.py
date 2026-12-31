"""Whole jobs of somebody who has to choose, played by `mock/choice`."""

import pytest

from dobby.checks.kinds.choices import RecommendationMatches
from dobby.checks.kinds.citations import CitationsLocated
from dobby.checks.kinds.support import ConclusionsFollow
from dobby.choices.drafting import Cell, Draft
from dobby.choices.matter import Value
from dobby.choices.setting_out import Choices
from dobby.contract import (
    CommandCreate,
    CommandKind,
    Importance,
    ImportanceChange,
    JobStatus,
)
from dobby.engine import news
from dobby.engine.agents import lead_strand
from dobby.engine.assembly import build_kit
from dobby.engine.kit import Hold
from dobby.services import Services
from dobby.store.tables import MessageRow, SpendEntryRow
from tests.support.choosing import PRICE, WAIT

from .harness import Engine, with_few_checks
from .test_material import about, add_job, handed

OFFERS = (
    "Name | price in € | delivery in weeks | warranty in years\n"
    "Brandt | 48,000 | 8 | 5\n"
    "Kranz | 44,000 | 14 | 5\n"
    "Vogel | 56,000 | 9 | not said\n"
)
REQUEST = "Which supplier should we take? The price matters a lot to us."


@pytest.fixture
def product(services: Services) -> Services:
    checks = (CitationsLocated(), ConclusionsFollow(), RecommendationMatches())
    return with_few_checks(services, *checks)


async def test_from_the_offers_to_a_changed_mind_and_the_text_brought_in_line(
    engine: Engine,
) -> None:
    services = engine.services
    job_id = await add_job(
        engine,
        REQUEST,
        await handed(engine, "offers.txt", OFFERS),
        model=f"{engine.gateway_id}/mock/choice",
    )
    engine.start()
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, await about(engine, job_id, outcome)
    [choice] = await services.choice_reader.of_job(job_id)
    assert (choice.winner, choice.close, choice.text_says) == ("Brandt", True, "")
    assert choice.criteria[0].said == "The price matters a lot to us."
    assert choice.options[2].values[2].text == "", "what the file does not say stays unknown"
    assert "We recommend Brandt.[^c4]" in await engine.text(job_id, "Recommendation.md")

    asked = len(await engine.rows(SpendEntryRow, job_id))
    change = ImportanceChange(criterion="delivery", importance=Importance.NONE)
    changed = await services.choices.set_importance(job_id, choice.id, change, engine.owner)
    assert (changed.winner, changed.text_says) == (
        "Kranz",
        "The text recommends Brandt, and Kranz comes first here.",
    )
    assert (await engine.job(job_id)).status == JobStatus.PARTIAL
    assert len(await engine.rows(SpendEntryRow, job_id)) == asked

    word = CommandCreate(kind=CommandKind.REVISE, text="Bring the text in line with the choice.")
    await services.commands.send(job_id, word, engine.owner)
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, await about(engine, job_id, outcome)
    assert "We recommend Kranz.[^c4]" in await engine.text(job_id, "Recommendation.md")
    [choice] = await services.choice_reader.of_job(job_id)
    assert (choice.text_says, choice.criteria[1].set_by) == ("", engine.owner.name)


async def test_a_job_with_nothing_to_choose_never_sees_the_tool(engine: Engine) -> None:
    job_id = await add_job(
        engine,
        "Sum up the offer in A.",
        await handed(engine, "offers.txt", "Brandt asks 48,000 euros."),
        model=f"{engine.gateway_id}/mock/documents",
    )
    engine.start()
    await engine.until_done(job_id)
    assert not (await engine.job(job_id)).to_choose


async def test_an_agent_at_work_hears_what_counts_for_them_now(engine: Engine) -> None:
    services = engine.services
    kit = build_kit(services)
    job_id = await engine.add_job(request="Which supplier should we take? Price matters a lot.")
    lease = await kit.leases.claim(1)
    assert lease is not None
    hold = Hold(kit, lease)
    strand = await lead_strand(hold)
    wait = WAIT.model_copy(update={"said": ""})
    draft = Draft(
        question="Which supplier should we take?",
        options=["Brandt", "Kranz"],
        criteria=[PRICE.model_copy(update={"said": "Price matters a lot"}), wait],
        values=[
            Cell(name, criterion.name, Value(low=figure, high=figure, reason="As they told us."))
            for name, figures in (("Brandt", (48_000, 8)), ("Kranz", (44_000, 14)))
            for criterion, figure in zip((PRICE, WAIT), figures, strict=True)
        ],
    )
    choices = Choices(services.database, services.events, services.clock, services.evidences)
    choice, _ = await choices.set_out(job_id, draft)
    change = ImportanceChange(criterion="delivery time", importance=Importance.NONE)
    await services.choices.set_importance(job_id, choice.id, change, engine.owner)
    await news.pass_on(hold, strand.id)
    told = "\n".join(str(each.raw) for each in await engine.rows(MessageRow, job_id))
    assert "has said on the page how much something counts for them" in told
    assert "Kranz comes first" in told
    assert "Bring the text in line with it." in told
