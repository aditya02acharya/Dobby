import asyncio

import pytest
from sqlalchemy import select, update

from dobby.contract import PromptVersion
from dobby.core.errors import Conflict, NotFound
from dobby.prompts.files import shipped
from dobby.prompts.template import BadPrompt
from dobby.store.tables import JobRow, PromptVersionRow
from tests.support.rows import MOMENT, job_row

NAME = "tool.cite"


def version(name: str = "12", text: str = "Record one claim.", model: str = "") -> PromptVersion:
    return PromptVersion(
        name=NAME, version=name, active=False, origin="person", text=text, model=model,
        created_at=MOMENT,
    )  # fmt: skip


async def test_a_version_is_used_once_it_is_activated_and_can_be_taken_back(services):
    prompts, original = services.prompts, shipped()[NAME]
    await prompts.save(version())
    await prompts.refresh()
    assert prompts.current(NAME) == original, "saving alone changes nothing"

    await prompts.activate(NAME, "12", by="Ann")
    assert prompts.render(NAME).text == "Record one claim."
    await prompts.save(version("13", "Record a claim."))
    await prompts.activate(NAME, "13", by="Ann")
    shown = {each.version: each.active for each in await prompts.versions() if each.name == NAME}
    assert shown == {original.version: False, "12": False, "13": True}

    await prompts.activate(NAME, original.version, by="Ann")
    assert prompts.current(NAME) == original
    shown = {each.version: each.active for each in await prompts.versions() if each.name == NAME}
    assert shown == {original.version: True, "12": False, "13": False}


async def test_a_version_for_one_model_leaves_the_others_alone(services):
    prompts = services.prompts
    await prompts.save(version("12", "For everyone."))
    await prompts.save(version("12", "For the small one.", model="g/small"))
    await prompts.activate(NAME, "12", by="Ann")
    await prompts.activate(NAME, "12", model="g/small", by="Ann")
    assert prompts.render(NAME, model="g/small").text == "For the small one."
    assert prompts.render(NAME, model="g/large").text == "For everyone."

    original = shipped()[NAME].version
    await prompts.activate(NAME, original, model="g/small", by="Ann")
    assert prompts.render(NAME, model="g/small").text == "For everyone."


async def test_what_cannot_be_used_is_not_stored(services):
    with pytest.raises(BadPrompt):
        await services.prompts.save(version(text="Record {{this}}."))
    with pytest.raises(Conflict):
        await services.prompts.save(version(shipped()[NAME].version))
    await services.prompts.save(version())
    with pytest.raises(Conflict):
        await services.prompts.save(version(text="Other words."))
    with pytest.raises(NotFound):
        await services.prompts.activate(NAME, "9", by="Ann")
    with pytest.raises(NotFound):
        await services.prompts.activate("nothing", "1", by="Ann")


async def test_an_old_version_that_no_longer_fits_does_not_stop_the_work(services, caplog):
    await services.prompts.save(version())
    await services.prompts.activate(NAME, "12", by="Ann")
    async with services.database.session() as session:
        await session.execute(update(PromptVersionRow).values(text="It needs {{a_former_input}}."))
    await services.prompts.refresh()
    assert services.prompts.current(NAME) == shipped()[NAME]
    assert "Using the shipped tool.cite" in caplog.text
    shown = {each.version: each.active for each in await services.prompts.versions()
             if each.name == NAME}  # fmt: skip
    assert shown == {shipped()[NAME].version: True, "12": False}, "the list says what is in use"


async def test_two_people_who_activate_at_once_do_not_get_in_each_others_way(services):
    names = [str(number) for number in range(12, 18)]
    for name in names:
        await services.prompts.save(version(name))
    await asyncio.gather(*(services.prompts.activate(NAME, name, by="Ann") for name in names))
    async with services.database.session() as session:
        active = (
            await session.scalars(select(PromptVersionRow.version).where(PromptVersionRow.active))
        ).all()
    assert len(active) == 1


async def test_a_job_keeps_a_record_of_the_words_it_used(services):
    async with services.database.session() as session:
        job = job_row()
        session.add(job)
    prompts = services.prompts
    await prompts.record(job.id, prompts.render("tool.cite"), prompts.render("lead"))
    await prompts.record(job.id, prompts.render("tool.recall"))
    async with services.database.session() as session:
        stored = await session.get_one(JobRow, job.id)
    assert stored.prompt_versions == {
        name: shipped()[name].version for name in ("tool.cite", "lead", "tool.recall")
    }
