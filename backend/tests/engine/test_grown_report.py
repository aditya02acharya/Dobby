"""A finished report grows: what nobody asked about stays as it is, byte for byte."""

from typing import Any

import pytest

from dobby.checks.kinds.citations import CitationsLocated, FiguresMatchSources
from dobby.contract import CommandKind, JobStatus, VersionCreate
from dobby.services import Services

from .harness import Engine, with_few_checks
from .script import Reply, Script, answer, call, submits, use, writes
from .test_material import add_job, handed
from .test_whole_jobs import substantial

NAME = "Bus report.md"
CLAIMS = [f"Route {n} is served by {10 + n} buses" for n in range(1, 9)]
FACTS = ". ".join(CLAIMS) + "."
CITED = [f"{claim}.[^c{n}]" for n, claim in enumerate(CLAIMS, 1)]
OTHERS = [f"Paragraph {n} describes what the drivers of depot {n} do." for n in range(9, 31)]
REPORT = "\n\n".join([*CITED, *OTHERS])
OLD, NEW = OTHERS[-1], "Paragraph 30 names the chargers, which section 2 lists."
OWN = "Paragraph 12 is what Tessa wrote about the drivers."
SECTION = "## Chargers\n\nNorth has 30 chargers and Harbour has 18."
LINES = [
    {"text": f"Describes route {n}", "words": f"route {n}", "how_checked": "Look."}
    for n in range(1, 13)
]


@pytest.fixture
def product(services: Services) -> Services:
    return with_few_checks(services, CitationsLocated(), FiguresMatchSources())


def _work(request: Any) -> Reply:
    """Reads, cites and writes; and in round 2 edits two places of what there is."""
    if "Also list the depots" in str(request.messages):
        if len(request.results("read_file")) < 2:
            return use(request, "read_file", name="B")
        if not request.results("edit_deliverable"):
            grown = {"passage": OLD, "replacement": f"{NEW}\n\n{SECTION}"}
            return use(request, "edit_deliverable", filename=NAME, **grown)
        return submits(request)
    if not request.results("read_file"):
        return use(request, "read_file", name="A")
    if not request.results("cite"):
        quotes = [{"source": 1, "quote": claim} for claim in CLAIMS]
        return Reply(
            calls=tuple(
                call(request, "cite", statement=f"{claim}.", kind="finding", quotes=[quote])
                for claim, quote in zip(CLAIMS, quotes, strict=True)
            )
        )
    if not request.results("write_deliverable"):
        return writes(request, REPORT, NAME)
    return submits(request)


async def test_a_finished_report_grows_and_the_rest_stays(engine: Engine, script: Script) -> None:
    script.triage = substantial(clauses=LINES)
    script.work = _work
    script.amend = lambda request: answer(
        request,
        lines=[
            {
                "words": "Also list the depots with their chargers",
                "line": 0,
                "text": "Lists the depots with their chargers",
                "how_checked": "Look for each depot.",
            }
        ],
    )
    engine.start()
    routes = await handed(engine, "routes.txt", FACTS)
    job_id = await add_job(engine, "Describe the routes 1 to 12.", routes)
    first = await engine.until_done(job_id)
    assert first.status == JobStatus.COMPLETE, first.gaps
    services = engine.services
    [report] = await services.deliverables.of_job(job_id)
    own = REPORT.replace(OTHERS[3], OWN)
    edit = VersionCreate(text=own, base_version=report.current_version)
    await services.deliverables.edit(job_id, report.id, edit, engine.owner)
    engine.clock.advance(60)

    chargers = await handed(engine, "chargers.csv", "depot;chargers\nNorth;30\nHarbour;18\n")
    await engine.tell(
        job_id,
        CommandKind.REVISE,
        "Also list the depots with their chargers",
        materials=[chargers],
    )

    async def ended() -> Any:
        detail = await services.jobs.detail(job_id)
        return detail if detail.round == 2 and detail.outcome else None

    detail = await engine.until(ended, "the second round")
    assert detail.outcome.status == JobStatus.COMPLETE, detail.outcome.gaps
    assert len(detail.brief.clauses) == 13
    text = await engine.text(job_id, NAME)
    assert text == own.replace(OLD, f"{NEW}\n\n{SECTION}")
    [one, two] = detail.rounds
    assert two.materials == ["B"]
    [changed] = two.files
    assert changed.first == [NEW, "Chargers", "North has 30 chargers and Harbour has 18."]
    assert one.spent_usd
    assert two.spent_usd
