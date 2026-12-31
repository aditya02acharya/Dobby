"""Whole jobs in which something was handed over only for its look."""

import io

import pptx
import pytest

from dobby.checks.kinds.across import MaterialCovered
from dobby.checks.kinds.citations import CitationsLocated
from dobby.checks.kinds.left_over import NothingLeftOver
from dobby.checks.kinds.looks import LookFollowed
from dobby.contract import JobStatus, MaterialUse
from dobby.services import Services
from dobby.store.tables import DeliverableRow
from tests.support import looks

from .harness import Engine, with_few_checks
from .script import Reply, Script, submits, use
from .test_material import about, add_job, handed
from .test_whole_jobs import substantial

FACTS = "\n".join(
    f"Depot number {number} had {number * 7} electric buses in service in 2026."
    for number in range(1, 9)
)


@pytest.fixture
def product(services: Services) -> Services:
    checks = (CitationsLocated(), MaterialCovered(), LookFollowed(), NothingLeftOver())
    return with_few_checks(services, *checks)


async def test_eight_slides_in_the_look_of_another_deck(engine: Engine) -> None:
    """Played by `mock/deck`, from the request to the file that somebody downloads."""
    job_id = await add_job(
        engine,
        "Make eight slides from A in the look of B.",
        await handed(engine, "facts.txt", FACTS),
        await handed(engine, "brand.pptx", looks.deck(), use=MaterialUse.LOOK),
        model=f"{engine.gateway_id}/mock/deck",
    )
    engine.start()
    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, await about(engine, job_id, outcome)
    assert "It has the look of B." in outcome.shown

    [made] = await engine.rows(DeliverableRow, job_id)
    file = await engine.services.deliverables.export(made.id, 1, "pptx")
    data = await engine.services.blobs.get(file.sha256)
    assert looks.found_in(data) == []
    slides = pptx.Presentation(io.BytesIO(data)).slides
    assert len(slides) == 8
    assert "7 electric buses" in slides[1].placeholders[1].text_frame.text


async def test_the_agent_gets_the_colours_as_data_and_none_of_the_words(
    engine: Engine, script: Script
) -> None:
    script.triage = substantial(
        deliverables=[{"kind": "interactive", "title": "Buses", "look": "A"}]
    )
    page = "<!doctype html><html lang=en><title>Buses</title><h1>Buses</h1></html>"

    def work(request) -> Reply:
        if not request.results("write_deliverable"):
            return use(request, "write_deliverable", filename="buses.html", text=page)
        return submits(request)

    script.work = work
    brand = await handed(engine, "brand.pptx", looks.deck(), use=MaterialUse.LOOK)
    job_id = await add_job(engine, "Make a page in the look of A.", brand)
    engine.start()
    outcome = await engine.until_done(job_id)

    told = script.work_requests[0].told
    [said] = [part for part in told.split("<outside") if "accent1 #E4572E" in part]
    assert said.startswith(' from="A">')
    assert "Titles in Georgia, text in Verdana." in said
    assert "Nobody checked whether this has the look of A." in outcome.not_tried
    everything = "\n".join(m.text for r in script.seen for m in r.messages)
    assert not [what for what, words in looks.PLANTED.items() if words in everything]
