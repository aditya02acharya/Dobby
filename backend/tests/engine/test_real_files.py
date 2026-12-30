"""Jobs that make files, with the real sandbox and every check there is."""

import time
from collections.abc import Generator

import httpx2
import pytest
from starlette.responses import Response

from dobby.contract import CheckStatus, CommandKind, DeliverableKind, JobStatus, Support
from dobby.services import Services
from tests.support import sandbox
from tests.support.web import Site

from .harness import Engine
from .script import Script, submits, use, writes
from .test_whole_jobs import researches, substantial

pytestmark = pytest.mark.skipif(not sandbox.available(), reason="needs the sandbox image")

WORKBOOK = """
from openpyxl import Workbook
book = Workbook()
sheet = book.active
sheet.title = "Costs"
sheet.append(["Year", "Buses", "Cost per bus (EUR)", "Total (EUR)"])
for row, (year, buses) in enumerate([(2025, 40), (2026, 64)], 2):
    sheet.append([year, buses, 410000, f"=B{row}*C{row}"])
sheet.append(["Total", "=SUM(B2:B3)", None, "=SUM(D2:D3)"])
sheet.column_dimensions["C"].width = 20
book.save("bus_costs.xlsx")
print("rows", sheet.max_row)
"""


@pytest.fixture(scope="module")
def running() -> Generator[tuple[str, str]]:
    with sandbox.running_sandbox() as (url, token):
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            try:
                if httpx2.get(f"{url}/health", timeout=2).status_code == 200:
                    break
            except httpx2.HTTPError:
                pass
            time.sleep(0.2)
        yield url, token


@pytest.fixture
def sandbox_address(running: tuple[str, str]) -> tuple[str, str]:
    return running


@pytest.fixture
def product(services: Services) -> Services:
    return services


async def test_a_spreadsheet(engine: Engine, script: Script) -> None:
    script.triage = substantial(
        deliverables=[{"kind": "spreadsheet", "title": "Cost model"}],
        clauses=[{"text": "Add up the cost of 104 buses", "origin": "stated", "how_checked": ""}],
    )

    def work(request):
        if not (runs := request.results("run_code")):
            return use(request, "run_code", code=WORKBOOK, purpose="Building the workbook")
        assert "rows 4" in runs[0].text
        assert "bus_costs.xlsx" in runs[0].text
        if not request.results("register_file"):
            return use(request, "register_file", path="bus_costs.xlsx")
        if not request.results("read_file"):
            return use(request, "read_file", name="bus_costs.xlsx")
        return submits(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job("Build a cost model for 104 buses in a spreadsheet")
    outcome = await engine.until_done(job_id)
    checks = await engine.services.checks.list(job_id)
    about = [(check.name, check.status.value, check.summary) for check in checks]
    assert not [check for check in checks if check.status == CheckStatus.COULD_NOT_RUN], about
    assert outcome.status == JobStatus.COMPLETE, about
    (deliverable,) = await engine.services.deliverables.of_job(job_id)
    assert deliverable.kind == DeliverableKind.SPREADSHEET
    assert deliverable.filename == "bus_costs.xlsx", "the file that was promised, not another one"
    read = next(each for each in script.work_requests[-1].results("read_file"))
    assert "42640000" in read.text.replace(",", "").replace(" ", ""), read.text


async def test_a_cited_paper_passes_every_check(engine: Engine, script: Script) -> None:
    script.triage = substantial()
    script.work = researches
    engine.start()
    job_id = await engine.add_job("Write a report on electric buses in Velmora")
    outcome = await engine.until_done(job_id)
    checks = await engine.services.checks.list(job_id)
    about = [(check.name, check.status.value, check.summary) for check in checks]
    assert outcome.status == JobStatus.COMPLETE, about
    (claim,) = await engine.services.evidences.of_job(job_id)
    assert claim.evidence[0].support == Support.SUPPORTED


async def test_cancelling_in_the_middle_of_a_program(engine: Engine, script: Script) -> None:
    script.work = lambda request: use(
        request, "run_code", code="import time; time.sleep(600)", purpose="Counting for ever"
    )
    engine.start()
    job_id = await engine.add_job()

    async def running_now() -> bool:
        return (await engine.job(job_id)).activity == "Counting for ever"

    await engine.until(running_now)
    began = time.monotonic()
    await engine.tell(job_id, CommandKind.CANCEL)
    await engine.until_status(job_id, JobStatus.CANCELLED)
    assert time.monotonic() - began < 15


async def test_a_program_that_was_interrupted_is_not_run_again(
    engine: Engine, script: Script
) -> None:
    def work(request):
        if not (runs := request.results("run_code")):
            return use(request, "run_code", code="import time; time.sleep(600)", purpose="Counting")
        assert "nobody saw how it ended" in runs[0].text
        if not request.results("write_deliverable"):
            return writes(request, "It was interrupted.")
        return submits(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job()

    async def running_now() -> bool:
        return (await engine.job(job_id)).activity == "Counting"

    await engine.until(running_now)
    await engine.tell(job_id, CommandKind.PAUSE)
    await engine.until_status(job_id, JobStatus.PAUSED)
    await engine.tell(job_id, CommandKind.RESUME)
    await engine.until_done(job_id)
    assert await engine.text(job_id) == "It was interrupted."


async def test_a_data_file_from_the_web_is_there_for_programs(
    engine: Engine, script: Script, site: Site
) -> None:
    site.pages["/fleet.csv"] = Response("depot,buses\nA,16\nB,88\n", media_type="text/csv")
    program = """
import csv
print("total", sum(int(row["buses"]) for row in csv.DictReader(open("sources/1.csv"))))
"""

    def work(request):
        if not (opened := request.results("open_page")):
            return use(request, "open_page", url=f"{site.url}/fleet.csv")
        assert "sources/1.csv" in opened[0].text
        if not request.results("run_code"):
            return use(request, "run_code", code=program)
        if not request.results("write_deliverable"):
            return writes(request, "There are 104 buses.")
        return submits(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job()
    await engine.until_done(job_id)
    (ran,) = script.work_requests[-1].results("run_code")
    assert "total 104" in ran.text, ran.text


async def test_a_page_of_its_own_is_opened_in_a_browser(engine: Engine, script: Script) -> None:
    program = """
from pathlib import Path
Path("site").mkdir(exist_ok=True)
Path("site/index.html").write_text("<!doctype html><title>Buses</title><h1>Fleet</h1>")
"""

    def work(request):
        if not request.results("run_code"):
            return use(request, "run_code", code=program)
        if not request.results("browse_local"):
            return use(request, "browse_local", path="site/index.html")
        if not request.results("write_deliverable"):
            return writes(request, "The page works.")
        return submits(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job()
    await engine.until_done(job_id)
    (seen,) = script.work_requests[-1].results("browse_local")
    assert "Buses" in seen.text, seen.text
