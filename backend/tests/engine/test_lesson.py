"""A page to learn from, and a scanned letter, from the request to the outcome, with every check and
the real sandbox. The page is made by `mock/lesson`, which sees."""

import io

import pytest
from PIL import Image

from dobby.checks.kinds.controls import ControlsRespond, RunsAlone
from dobby.checks.kinds.designs import InteractionsWork
from dobby.checks.kinds.interactive import AnswersHold
from dobby.contract import CheckStatus, DeliverableKind, JobStatus, ModelEdit, Used
from dobby.services import Services
from dobby.store.tables import ToolCallRow
from tests.support import documents

from . import harness
from .harness import Engine
from .script import Script, submits, use, writes
from .test_material import add_job, handed
from .test_whole_jobs import substantial

pytestmark = pytest.mark.real_sandbox


@pytest.fixture
def gateway_url(script: Script):
    from mock_gateway.model import Model
    from mock_gateway.scenarios import lesson
    from mock_gateway.settings import Settings as MockSettings
    from mock_gateway.testing import running_gateway
    from mock_gateway.usage import Price

    engine = Model("mock/engine", "mock/engine", "Follows a script.", script.respond, vision=True)
    blind = Model("mock/blind", "mock/blind", "Follows a script.", script.respond)
    dear = Price.per_million("2", "10")
    large = Model(
        "mock/large", "mock/large", "Follows a script.", script.respond, price=dear, reasoning=True
    )
    models = [engine, blind, large, *lesson.models(MockSettings())]
    with running_gateway(MockSettings(), models) as url:
        yield url


async def test_a_lesson_from_the_request_to_the_outcome(
    engine: Engine, services: Services, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(harness, "_PATIENCE", 400.0)  # a browser goes through the page six times
    model = f"{engine.gateway_id}/mock/lesson"
    await services.models.edit(model, ModelEdit(makes_pages=True), engine.owner)
    engine.start()
    job_id = await engine.add_job(
        "Make a page that teaches percentages.", model=model, review_model=model
    )
    outcome = await engine.until_done(job_id)
    checks = {each.name: each for each in await services.checks.list(job_id)}
    about = [(each.name, each.status.value, each.summary) for each in checks.values()]
    assert outcome.status == JobStatus.COMPLETE, about
    [lesson] = await services.deliverables.of_job(job_id)
    assert (lesson.kind, lesson.used) == (DeliverableKind.DOCUMENT, Used.HERE)
    for checker in (RunsAlone, ControlsRespond, AnswersHold, InteractionsWork):
        assert checks[checker.name].status == CheckStatus.PASSED, about
    said = " ".join([*outcome.shown, *outcome.not_tried])
    assert "It was not opened in Safari or Firefox." in outcome.usual, "true of every page"
    assert not set(outcome.usual) & {*outcome.not_tried, *outcome.disclosures}
    assert "Each of its 6 questions was answered in the page" in said
    calls = {each.tool: each for each in await engine.rows(ToolCallRow, job_id)}
    tried = calls["browse_local"]
    assert tried.data.get("problems") == 0, (tried.result, tried.error)
    assert len(tried.data["pictures"]) == 2
    (picture,) = calls["look_at"].data["pictures"]
    with Image.open(io.BytesIO(await services.blobs.get(picture["sha256"]))) as image:
        assert image.width > 1_000


async def test_a_page_made_with_python_as_the_guide_says(
    engine: Engine, script: Script, services: Services, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The guide is read, its first example is run, and what it makes is handed over and tried."""
    monkeypatch.setattr(harness, "_PATIENCE", 400.0)
    script.triage = substantial(deliverables=[{"kind": "answer", "title": "Croissants"}])

    def work(request):
        if not (guide := request.results("read_file")):
            return use(request, "read_file", name="guides/pages.md")
        if not request.results("run_code"):
            code = guide[0].text.partition("```python\n")[2].partition("```")[0]
            code += "\nfrom pathlib import Path\nPath('order.html').rename('croissants.html')"
            return use(request, "run_code", code=code, language="python")
        if not request.results("register_file"):
            return use(request, "register_file", path="croissants.html")
        return submits(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job("Croissants?", model=f"{engine.gateway_id}/mock/large")
    await engine.until_done(job_id)
    calls = {each.tool: each for each in await engine.rows(ToolCallRow, job_id)}
    [page] = await services.deliverables.of_job(job_id)
    assert (page.kind, page.filename) == (DeliverableKind.ANSWER, "croissants.html"), [
        (each.tool, each.result, each.error) for each in calls.values()
    ]
    checks = {each.name: each for each in await services.checks.list(job_id)}
    about = [(each.name, each.status.value, each.summary) for each in checks.values()]
    for checker in (RunsAlone, ControlsRespond, AnswersHold):
        assert checks[checker.name].status == CheckStatus.PASSED, about


@pytest.mark.parametrize("sees", [True, False])
async def test_after_a_repair_the_page_is_seen_in_the_next_step(
    engine: Engine, script: Script, sees: bool
) -> None:
    good = (
        '<!doctype html><html lang="en"><title>Buses</title>'
        '<meta name="viewport" content="width=device-width"><main><h1 id="a">-</h1></main>'
        "<script>a.textContent = 'Fine'</script>"
    )

    def work(request):
        written, tried = request.results("run_code"), request.results("browse_local")
        if len(written) == len(tried):
            if len(tried) == 2:
                done = request.results("write_deliverable")
                return submits(request) if done else writes(request, "It is repaired.")
            page = good if tried else good.replace("a.textContent", "b.textContent")
            code = f"open('page.html', 'w').write({page!r})"
            return use(request, "run_code", code=code, language="python")
        return use(request, "browse_local", path="page.html")

    script.work = work
    model = f"{engine.gateway_id}/mock/{'engine' if sees else 'blind'}"
    engine.start()
    job_id = await engine.add_job("Repair my page", model=model)
    outcome = await engine.until_done(job_id)
    assert outcome.status in (JobStatus.COMPLETE, JobStatus.PARTIAL), outcome
    broken, repaired = [
        each for each in await engine.rows(ToolCallRow, job_id) if each.tool == "browse_local"
    ]
    assert "b is not defined" in broken.result
    assert repaired.data["problems"] == 0, repaired.result
    after = next(r for r in script.work_requests if len(r.results("browse_local")) == 2)
    # Both sizes, before and after the repair.
    assert sum(each.images for each in after.messages) == (4 if sees else 0)


async def test_a_scanned_letter_is_said_to_have_been_read_by_sight(
    engine: Engine, script: Script
) -> None:
    script.triage = substantial()

    def work(request):
        if len(request.results("look_at")) < 2:
            page = len(request.results("look_at")) + 1
            return use(request, "look_at", name="A", page=page)
        if not request.results("write_deliverable"):
            text = "# Letter\n\nThe letter was read from a scan."
            return use(request, "write_deliverable", filename="report.md", text=text)
        return use(request, "submit")

    script.work = work
    letter = await handed(engine, "letter.pdf", documents.scanned("", ""))
    job_id = await add_job(engine, "Report on the letter", letter)
    engine.start()
    outcome = await engine.until_done(job_id)
    (given,) = await engine.services.materials.of_job(job_id)
    assert given.covered.words == "All 2 pages"
    assert (
        "letter.pdf was read by sight, which no program can check. Compare what matters to you "
        "with it." in outcome.not_tried
    )
