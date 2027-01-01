"""What becomes of a page that cannot be made right, and of what a reviewer wants mended."""

from types import SimpleNamespace
from typing import Any

import pytest
from mock_gateway.request import ModelRequest

from dobby.checks.context import CheckContext
from dobby.checks.kinds.pages import MEND_FIRST, PageAsItStands, ResultReviewed
from dobby.checks.registry import CheckResult, Stage, failed, passed
from dobby.contract import CheckStatus, Deliverable, DeliverableKind, JobStatus, Proof
from dobby.engine.checking import _put_words_first
from dobby.services import Services
from dobby.store.tables import ToolCallRow

from .harness import Engine, with_few_checks
from .script import Reply, Script, submits, writes
from .test_whole_jobs import substantial

WORDS = "Velmora runs 104 electric buses, and the next order is due in May."
PAGE = (
    '<!doctype html><html lang="en"><title>Buses</title><meta charset="utf-8">'
    f'<meta name="viewport" content="width=device-width"><main><h1>{WORDS}</h1></main></html>'
)


class Stands(PageAsItStands):
    """Without a browser."""

    stage = Stage.CODE

    async def run(self, ctx: CheckContext) -> CheckResult:
        is_broken = b"broken" in await ctx.data()
        return failed("It is broken.") if is_broken else passed("It works.")


class Reviewed(ResultReviewed):
    async def run(self, ctx: CheckContext) -> CheckResult:
        small = Proof(label=MEND_FIRST, kind="text", content="The date: it stands at the end.")
        return passed("It can be used as it is.", small)


@pytest.fixture
def product(request: pytest.FixtureRequest, services: Services) -> Services:
    if request.node.get_closest_marker("real_sandbox"):
        return services
    more = [Reviewed()] if "small" in request.node.name else [Stands()]
    return with_few_checks(services, *more)


async def files(engine: Engine, job_id: str) -> dict[str, Deliverable]:
    return {each.filename: each for each in await engine.services.deliverables.of_job(job_id)}


def was_told(request: ModelRequest, words: str) -> bool:
    return any(words in each.text for each in request.messages)


@pytest.mark.parametrize("is_mended", [False, True])
async def test_the_words_come_first_while_the_page_is_broken(
    engine: Engine, script: Script, is_mended: bool
) -> None:
    script.triage = substantial()

    def work(request: ModelRequest) -> Reply:
        done = len(request.results("write_deliverable"))
        wanted = was_told(request, "with write_deliverable as buses-words.md")
        if not done:
            return writes(request, PAGE.replace("due in", "broken in"), "buses.html")
        if wanted and done == 1:
            return writes(request, WORDS, "buses-words.md")
        if wanted and done == 2 and is_mended:
            return writes(request, PAGE, "buses.html")
        return submits(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job()
    outcome = await engine.until_done(job_id)
    made = await files(engine, job_id)
    page, words = made["buses.html"], made["buses-words.md"]
    if is_mended:
        assert outcome.status == JobStatus.COMPLETE, outcome
        assert (page.same_as, words.same_as) == (None, page.id)
    else:
        assert outcome.status == JobStatus.PARTIAL, outcome
        assert (page.same_as, words.same_as) == (words.id, None)
        assert len(outcome.gaps) == 1, "the fault is named"


async def test_a_document_of_the_same_name_is_not_taken_for_the_words(
    engine: Engine, script: Script
) -> None:
    script.triage = substantial()
    broken = PAGE.replace("due in", "broken in")

    def work(request: ModelRequest) -> Reply:
        done = len(request.results("write_deliverable"))
        if done < 2:
            text, name = ((WORDS, "buses.md"), (broken, "buses.html"))[done]
            return writes(request, text, name)
        return submits(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job()
    assert (await engine.until_done(job_id)).status == JobStatus.PARTIAL
    made = await files(engine, job_id)
    assert made["buses.html"].same_as is made["buses.md"].same_as is None


async def test_a_page_that_the_person_accepted_stays_first(
    engine: Engine, services: Services
) -> None:
    deliverables, job_id = services.deliverables, await engine.add_job()
    page = await deliverables.create(job_id, DeliverableKind.ANSWER, "Buses", "buses.html")
    words = await deliverables.create(job_id, DeliverableKind.ANSWER, "Words", "buses-words.md")
    for each, text in ((page, PAGE), (words, WORDS)):
        await deliverables.write(job_id, each.id, text.encode())
    hold: Any = SimpleNamespace(kit=services, job_id=job_id)
    fault: Any = SimpleNamespace(
        deliverable_id=page.id, status=CheckStatus.FAILED, accepted_in=None
    )
    for accepted_in, first in ((None, words.id), (1, page.id)):
        fault.accepted_in = accepted_in
        await _put_words_first(hold, [fault])
        made = {each.id: each.same_as for each in await deliverables.of_job(job_id)}
        assert made[first] is None, accepted_in


async def test_something_small_goes_back_once(engine: Engine, script: Script) -> None:
    script.triage = substantial()

    def work(request: ModelRequest) -> Reply:
        if not request.results("write_deliverable"):
            return writes(request, PAGE, "buses.html")
        return submits(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job()
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, outcome
    assert (await engine.job(job_id)).repairs == 1
    last = script.work_requests[-1]
    assert was_told(last, "The date: it stands at the end.")


@pytest.mark.real_sandbox
async def test_a_page_that_never_works_from_the_request_to_the_outcome(
    engine: Engine, script: Script, monkeypatch: pytest.MonkeyPatch
) -> None:
    from . import harness

    monkeypatch.setattr(harness, "_PATIENCE", 900.0)  # it is opened again after every attempt
    script.triage = substantial()
    broken = PAGE.replace("</main>", "</main><script>nothing.here()</script>")

    def work(request: ModelRequest) -> Reply:
        done = len(request.results("write_deliverable"))
        if not done:
            return writes(request, broken, "buses.html")
        if done == 1 and was_told(request, "with write_deliverable as buses-words.md"):
            return writes(request, WORDS, "buses-words.md")
        return submits(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job()
    outcome = await engine.until_done(job_id)
    calls: list[Any] = [
        each for each in await engine.rows(ToolCallRow, job_id) if each.tool == "submit"
    ]
    refused = [each for each in calls if "Not handed in yet" in f"{each.result}{each.error}"]
    assert len(refused) == 2
    assert outcome.status == JobStatus.PARTIAL, outcome
    made = await files(engine, job_id)
    assert made["buses.html"].same_as == made["buses-words.md"].id
    assert any("does not work" in each.text for each in outcome.gaps), outcome.gaps
