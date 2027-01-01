"""The form of a result: who may choose which, what each is told of it, and what that costs."""

from typing import Any

import pytest
from mock_gateway.model import Model
from mock_gateway.settings import Settings as MockSettings
from mock_gateway.testing import running_gateway
from mock_gateway.usage import Price

from dobby.contract import DeliverableKind, JobMode, JobStatus, ModelEdit, Phase, Used
from dobby.core.tokens import text_tokens
from dobby.prompts.files import shipped
from dobby.prompts.registry import render
from dobby.store.tables import DeliverableRow

from .harness import Engine
from .script import Script, submits, use, writes
from .test_whole_jobs import substantial

LARGE, SMALL = "mock/large", "mock/engine"


def words(**inputs: str) -> str:
    """The short prompt as it is sent."""
    return render(shipped()["form.words"], {"guide": "", "no_pages": ""} | inputs).text


FOR_SMALL = words(no_pages="yes")


@pytest.fixture
def gateway_url(script: Script):
    large = Price.per_million("2", "10")
    models = [
        Model(SMALL, SMALL, "Follows the script of a test.", script.respond),
        Model(LARGE, LARGE, "The same.", script.respond, price=large, reasoning=True, vision=True),
    ]
    with running_gateway(MockSettings(), models) as url:
        yield url


async def done(engine: Engine, name: str, request: str = "The plan for Saturday") -> str:
    job_id = await engine.add_job(request, model=f"{engine.gateway_id}/{name}")
    engine.start()
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, outcome
    return job_id


def reads_a_guide(request: Any) -> Any:
    if not request.results("read_file"):
        return use(request, "read_file", name="guides/pages.md")
    if not request.results("write_deliverable"):
        return writes(request, "Two buses.", "Result.md")
    return submits(request)


async def test_a_large_model_is_told_of_every_form_and_opens_the_long_guides_itself(
    engine: Engine, script: Script
) -> None:
    script.triage, script.work = substantial(), reads_a_guide
    job_id = await done(engine, LARGE)
    first, second, *_ = script.work_requests
    assert shipped()["form"].system in first.system
    assert "dobby_page" not in first.told, "nobody pays for a guide that is not opened"
    assert first.offers("look_at"), "whoever may draw has to look at it"
    [said] = second.results("read_file")
    assert "def work(order: int, cost: float) -> dict:" in said.text
    assert "Checking it" in said.text, "one call returns all of it"
    assert "<outside" not in said.text, "what is marked so gives no instructions"
    versions = (await engine.job(job_id)).prompt_versions
    assert {"form", "page_reference", "drawing"} <= set(versions)
    assert "form.words" not in versions


async def test_a_model_that_nobody_knows_to_be_large_writes_words_and_files(
    engine: Engine, script: Script
) -> None:
    script.triage, script.work = substantial(), reads_a_guide
    job_id = await done(engine, SMALL)
    first, second, *_ = script.work_requests
    assert FOR_SMALL in first.system
    assert "guides/" not in first.system
    assert "dobby_page" not in second.results("read_file")[0].text
    assert "form" not in (await engine.job(job_id)).prompt_versions


async def test_the_owner_can_let_a_small_model_make_pages(engine: Engine, script: Script) -> None:
    ref = f"{engine.gateway_id}/{SMALL}"
    await engine.services.models.edit(ref, ModelEdit(makes_pages=True), engine.owner)
    script.triage, script.work = substantial(), reads_a_guide
    await done(engine, SMALL)
    assert shipped()["form"].system in script.work_requests[0].system


async def test_a_short_answer_of_a_large_model_may_still_be_a_page_or_a_picture(
    engine: Engine, script: Script
) -> None:
    """Triage calls "show me an owl" a short answer, and no model may say that it cannot draw when
    it can."""
    script.triage = {
        "mode": "direct",
        "title": "Owl",
        "deliverables": [{"kind": "answer", "title": "Owl", "used": "paper"}],
    }

    def work(request: Any) -> Any:
        if not request.results("read_file"):
            return use(request, "read_file", name="guides/form.md")
        if not request.results("write_deliverable"):
            return writes(request, "<!doctype html><title>Owl</title><p>Hoo", "owl.html")
        return submits(request)

    script.work = work
    job_id = await engine.add_job("Show me an owl", model=f"{engine.gateway_id}/{LARGE}")
    engine.start()
    await engine.until_done(job_id)
    first, second, *_ = script.work_requests
    assert words(guide="guides/form.md") in first.system
    assert "no drawing of your own" not in first.system
    assert "## Handing it over" in second.results("read_file")[0].text
    [owl] = await engine.rows(DeliverableRow, job_id)
    assert (owl.kind, owl.filename, owl.used) == (DeliverableKind.ANSWER, "owl.html", Used.PAPER)


async def test_an_older_job_that_promised_a_page_is_told_how_to_make_that_one(
    engine: Engine, script: Script
) -> None:
    script.work = lambda r: submits(r) if r.results("write_deliverable") else writes(r, "Red.")
    job_id = await engine.add_job("Teach percentages", phase=Phase.WORK, mode=JobMode.SUBSTANTIAL)
    await engine.services.deliverables.create(job_id, DeliverableKind.INTERACTIVE, "Lesson")
    engine.start()
    await engine.until_done(job_id)
    system = script.work_requests[0].system
    assert shipped()["interactive_page"].system in system
    assert FOR_SMALL not in system
    assert "interactive_page" in (await engine.job(job_id)).prompt_versions


@pytest.mark.parametrize(
    ("model", "mode", "most"),
    [(SMALL, "direct", 400), (LARGE, "direct", 400), (SMALL, "substantial", 400),
     (LARGE, "substantial", 1_200)],
)  # fmt: skip
async def test_a_job_that_needs_only_words_pays_hardly_more(
    engine: Engine, script: Script, model: str, mode: str, most: int
) -> None:
    """Tokens of the instructions on the form, which come with every step. A step without them has
    about 8,000 before its first message."""
    script.triage = substantial() if mode == "substantial" else {"mode": mode, "title": "Buses"}
    name = "Result.md" if mode == "substantial" else "answer.md"
    script.work = lambda r: submits(r) if r.results("write_deliverable") else writes(r, "2.", name)
    await done(engine, model)
    first = script.work_requests[0]
    forms = [shipped()["form"].system, FOR_SMALL, words(guide="guides/form.md")]
    [form] = [each for each in forms if each in first.system]
    assert text_tokens(form) <= most


async def test_where_a_result_is_used_goes_from_the_request_to_its_file(
    engine: Engine, script: Script
) -> None:
    script.triage = substantial(
        deliverables=[
            {"kind": "document", "title": "Rota", "used": "paper"},
            {"kind": "spreadsheet", "title": "Hours", "used": "elsewhere"},
            {"kind": "answer", "title": "Advice"},
        ]
    )
    script.work = submits
    job_id = await engine.add_job("A rota for the door, and the hours")
    engine.start()
    await engine.until_done(job_id)
    told = script.work_requests[0].told
    assert "It is for paper." in told
    assert "It is for use in another program." in told
    found = {row.title: row.used for row in await engine.rows(DeliverableRow, job_id)}
    assert found == {"Rota": Used.PAPER, "Hours": Used.ELSEWHERE, "Advice": Used.HERE}
