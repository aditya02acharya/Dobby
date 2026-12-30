"""GEPA from end to end. Needs the extra `optimise`."""

import asyncio
from dataclasses import replace
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from dobby.prompts.files import shipped
from dobby.services import Services
from dobby.store.tables import SpendEntryRow
from evals import commands
from evals.commands import Order

from .conftest import RULE

pytest.importorskip("dspy")

NAME = "support_review"


async def optimise(
    services: Services, order: Order, heard: list[str], writer: str = "", *, adopt: bool = True
) -> bool:
    return await commands.optimise(
        services, order, heard.append, writer=writer, calls=90, adopt=adopt
    )


async def test_the_optimiser_finds_the_missing_rule_and_the_gate_lets_it_in(
    evaluated, order, heard
):
    assert await optimise(evaluated, order, heard)
    model = (await evaluated.models.find("judge"))[0].ref
    found = evaluated.prompts.current(NAME, model=model)
    assert RULE in found.system
    assert found.user == shipped()[NAME].user, "only the instructions change"
    assert (order.folder / f"{NAME}@{found.version}.md").exists()


async def test_keep_writes_the_file_and_changes_nothing(evaluated, order, heard):
    assert await optimise(evaluated, order, heard, adopt=False)
    model = (await evaluated.models.find("judge"))[0].ref
    assert evaluated.prompts.current(NAME, model=model) == shipped()[NAME]
    assert list(order.folder.glob("*.md"))


async def test_a_writer_without_usable_ideas_leaves_the_prompt_as_it_is(evaluated, order, heard):
    assert not await optimise(evaluated, order, heard, writer="Mock/test/useless-writer")
    assert heard[-1] == "No wording did better than the one in use."


async def test_a_model_that_cannot_answer_ends_the_search_at_once(evaluated, order, heard):
    broken = replace(order, model="Mock/test/broken")
    assert not await optimise(evaluated, broken, heard, writer="Mock/test/judge")
    assert any("It ended early" in line and "broken" in line for line in heard)


async def test_the_search_leaves_enough_money_for_the_gate(evaluated, order, heard):
    little = replace(order, most_usd=Decimal("0.05"))
    await optimise(evaluated, little, heard)
    assert any("It ended early" in line and "$0.03" in line for line in heard)


async def test_an_interrupted_search_asks_nothing_more(evaluated, order, heard):
    search = asyncio.create_task(optimise(evaluated, order, heard))
    async with asyncio.timeout(60):
        while not await spent_calls(evaluated):
            await asyncio.sleep(0.02)
    search.cancel()
    with pytest.raises(asyncio.CancelledError):
        await search
    await asyncio.sleep(1)  # calls under way end
    asked = await spent_calls(evaluated)
    await asyncio.sleep(2)
    assert await spent_calls(evaluated) == asked


async def spent_calls(services: Services) -> int:
    async with services.database.session() as session:
        return await session.scalar(select(func.count()).select_from(SpendEntryRow)) or 0
