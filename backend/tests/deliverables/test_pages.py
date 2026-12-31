"""Pages, PDFs and workspace files, with the real sandbox."""

import asyncio
import io
from pathlib import Path

import openpyxl
import pypdf
import pytest
from PIL import Image

from dobby.contract import DeliverableKind, VersionCreate
from dobby.core.errors import Invalid
from dobby.deliverables.originals import Originals
from dobby.deliverables.pages import NotReady
from dobby.deliverables.service import Deliverables
from dobby.sandbox.client import Sandbox, SandboxStatus
from dobby.sandbox.errors import SandboxUnavailable
from dobby.sandbox.models import SandboxFile
from dobby.sources.extraction.extractor import Extractor
from tests.support.buses import Desk

REPORT = "# Buses\n\nThe city has 120 buses[^c1]. Only 104 carry passengers[^c2].\n"


async def test_each_kind_becomes_pages(desk: Desk, worker: Deliverables) -> None:
    book = openpyxl.Workbook()
    book.worksheets[0]["A1"] = "Buses"
    written = io.BytesIO()
    book.save(written)
    samples = [
        (DeliverableKind.DOCUMENT, "report.md", REPORT.encode()),
        (DeliverableKind.SLIDES, "deck.md", b"# Buses\n\n---\n\n## Two\n\nWords"),
        (DeliverableKind.SPREADSHEET, "fleet.xlsx", written.getvalue()),
        (DeliverableKind.DOCUMENT, "page.html", b"<h1>Buses</h1><p>104 run</p>"),
    ]
    for kind, filename, data in samples:
        row = await worker.create(desk.job.id, kind, "Buses", filename)
        await worker.write(desk.job.id, row.id, data)

        count = await worker.render(row.id, 1)

        assert count == (2 if kind is DeliverableKind.SLIDES else 1), filename
        page = await worker.page(desk.job.id, row.id, 1, 1)
        picture = Image.open(io.BytesIO(await desk.services.blobs.get(page)))
        assert picture.format == "PNG"
        assert len(set(picture.convert("L").tobytes())) > 5, filename  # not blank


async def test_a_program_has_no_pages_and_nothing_is_said_of_that(
    desk: Desk, worker: Deliverables
) -> None:
    row = await worker.create(desk.job.id, DeliverableKind.SOFTWARE, "Repair", "rates.py")
    await worker.write(desk.job.id, row.id, b"print(1)\n")

    assert await worker.render(row.id, 1) == 0

    [stored] = await worker.of_job(desk.job.id)
    assert stored.versions[0].render_note == ""


async def test_a_pdf_is_made_by_the_worker_and_labelled(desk: Desk, worker: Deliverables) -> None:
    report = await desk.deliver(REPORT)

    with pytest.raises(NotReady, match="being made"):  # the web server never draws by itself
        await desk.services.deliverables.export(report, 1, "pdf")
    assert await worker.render_waiting() == 1
    assert await worker.render_waiting() == 0
    file = await desk.services.deliverables.export(report, 1, "pdf")

    pdf = pypdf.PdfReader(io.BytesIO(await desk.services.blobs.get(file.sha256)))
    texts = [page.extract_text() for page in pdf.pages]
    assert "Draft, not complete" in texts[0]
    assert "Draft, not complete" in texts[1]
    assert "Only 104 carry passengers" in texts[1]
    assert any("104 were in passenger service" in text for text in texts)


async def test_a_pdf_of_an_older_version_is_made_when_somebody_wants_it(
    desk: Desk, worker: Deliverables
) -> None:
    report = await desk.deliver(REPORT)
    await desk.deliver(REPORT + "\nMore.\n")
    assert await worker.render_waiting() == 1  # nobody looks at the pages of the first version

    with pytest.raises(NotReady):
        await desk.services.deliverables.export(report, 1, "pdf")

    assert await worker.render_waiting() == 1
    assert await worker.render_waiting() == 0
    assert (await desk.services.deliverables.export(report, 1, "pdf")).filename.endswith(".pdf")


async def test_a_version_drawn_twice_at_once_is_drawn_well(
    desk: Desk, worker: Deliverables, sandbox_client: Sandbox
) -> None:
    services = desk.services
    second = Deliverables(  # another worker process
        services.database,
        services.events,
        services.blobs,
        services.clock,
        sandbox_client,
        Extractor(services.clock),
        Originals(services.database, services.blobs, services.looks),
    )
    report = await desk.deliver(REPORT)

    drawn = await asyncio.gather(
        worker.render(report, 1), worker.render(report, 1), second.render(report, 1)
    )

    assert drawn == [1, 1, 1]
    [stored] = await worker.of_job(desk.job.id)
    assert stored.versions[0].render_note == ""


class _Fragile(Sandbox):
    """Breaks on one file, as when a document uses up all memory, and is well otherwise."""

    def __init__(self) -> None:
        super().__init__("http://sandbox.invalid", lambda: None)
        self.workspaces: list[str] = []

    async def status(self) -> SandboxStatus:
        return SandboxStatus(ok=True, detail="")

    async def put(self, job_id: str, path: str, data: bytes | Path) -> SandboxFile:
        self.workspaces.append(job_id)
        raise SandboxUnavailable("The sandbox stopped answering.")

    async def clear(self, job_id: str) -> None:
        pass


async def test_a_file_that_breaks_the_sandbox_is_given_up_after_a_while(
    desk: Desk, worker: Deliverables
) -> None:
    services, sandbox = desk.services, _Fragile()
    drawing = Deliverables(
        services.database,
        services.events,
        services.blobs,
        services.clock,
        sandbox,
        Extractor(services.clock),
        Originals(services.database, services.blobs, services.looks),
    )
    report = await desk.deliver(REPORT)
    await desk.deliver("Another one.", "letter.md")

    done = [await drawing.render_waiting() for _ in range(4)]

    assert done == [0, 0, 2, 0]
    assert (
        len({each.split("-")[1] for each in sandbox.workspaces}) == 2
    )  # neither held up the other
    with pytest.raises(Invalid, match="No PDF could be made"):
        await services.deliverables.export(report, 1, "pdf")
    assert await worker.render(report, 1) == 1, "whoever asks for the check again gets a new try"
    await services.deliverables.export(report, 1, "pdf")


async def test_a_person_s_edit_gets_pages_too(desk: Desk, worker: Deliverables) -> None:
    report = await desk.deliver(REPORT)
    await worker.render(report, 1)
    person = (await desk.services.people.everyone())[0]
    edit = VersionCreate(text=f"{REPORT}\nMore.\n", base_version=1)
    await desk.services.deliverables.edit(desk.job.id, report, edit, person)

    assert await worker.render_waiting() == 1

    [stored] = await desk.services.deliverables.of_job(desk.job.id)
    assert [version.page_count for version in stored.versions] == [1, 1]


async def test_a_folder_from_the_workspace_becomes_a_website(
    desk: Desk, worker: Deliverables, sandbox_client: Sandbox
) -> None:
    job = desk.job.id
    await sandbox_client.put(job, "site/index.html", b"<link rel=stylesheet href=a.css><h1>Hi</h1>")
    await sandbox_client.put(job, "site/a.css", b"h1 { color: teal }")
    row = await worker.create(job, DeliverableKind.SOFTWARE, "Site")

    await worker.write_from_workspace(job, row.id, "site")

    [stored] = await worker.of_job(job)
    assert stored.filename.endswith(".zip")
    assert "Hi" in await worker.text(job, row.id)
    assert await worker.render(row.id, 1) == 1


async def test_a_workspace_workbook_is_stored_with_its_results(
    desk: Desk, worker: Deliverables, sandbox_client: Sandbox
) -> None:
    job = desk.job.id
    book = openpyxl.Workbook()
    sheet = book.worksheets[0]
    sheet["A1"], sheet["A2"] = 52, "=A1*2"
    written = io.BytesIO()
    book.save(written)
    await sandbox_client.put(job, "fleet.xlsx", written.getvalue())
    row = await worker.create(job, DeliverableKind.SPREADSHEET, "Fleet")

    await worker.write_from_workspace(job, row.id, "fleet.xlsx")

    assert "A2: 104" in await worker.text(job, row.id)
    [preview] = (await worker.content(job, row.id)).sheet
    assert preview.rows[1][0] == "104"


async def test_a_missing_workspace_file_is_explained(desk: Desk, worker: Deliverables) -> None:
    row = await worker.create(desk.job.id, DeliverableKind.DOCUMENT, "Report")

    with pytest.raises(Invalid, match=r"missing\.md"):
        await worker.write_from_workspace(desk.job.id, row.id, "missing.md")
