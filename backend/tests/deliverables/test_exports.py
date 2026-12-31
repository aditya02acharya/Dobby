"""What a recipient finds when opening a downloaded file."""

import io
import re
import zipfile

import docx
import openpyxl
import pptx
import pypdf
import pytest
from docx.document import Document
from docx.oxml.ns import qn
from pptx.dml.color import RGBColor

from dobby.contract import DeliverableKind, JobStatus, VersionCreate
from dobby.core.errors import Invalid
from dobby.deliverables.exports.label import Label
from dobby.deliverables.exports.notes import SourceNotes
from dobby.deliverables.exports.office import finished_deck
from dobby.deliverables.exports.packages import read_package
from dobby.deliverables.exports.stamped import stamped
from dobby.deliverables.service import ExportedFile
from dobby.store.tables import JobRow, OutcomeRow
from tests.support.buses import Desk
from tests.support.rows import MOMENT

REPORT = """# Buses in service

The city has **120 buses**[^c1]. Only 104 carry passengers[^c2].

## By depot

| Depot | Buses |
|---|---:|
| Harrow Lane | 104[^c2] |

- Connect the chargers
- Then buy more

```chart
type: column
title: Buses
Depot, Delivered, In service
Harrow Lane, 41, 25
Quayside, 45, 45
```
"""
SLIDES = """# Buses in service

December 2026

---

## Only 104 of 120 buses run

- 120 were delivered[^c1]
- 104 are in service[^c2]

Notes: Explain why the two figures differ.
"""


async def _finish(desk: Desk, status: JobStatus, *gaps: str) -> None:
    async with desk.services.database.session() as session:
        job = await session.get_one(JobRow, desk.job.id)
        job.status = status
        session.add(
            OutcomeRow(
                job_id=job.id,
                round=job.round,
                status=status,
                headline="Done",
                gaps=[{"text": gap} for gap in gaps],
                decided_at=MOMENT,
            )
        )


async def _export(
    desk: Desk, kind: DeliverableKind, filename: str, data: bytes, fmt: str = ""
) -> tuple[ExportedFile, bytes]:
    deliverables = desk.services.deliverables
    row = await deliverables.create(desk.job.id, kind, "Buses", filename)
    await deliverables.write(desk.job.id, row.id, data)
    file = await deliverables.export(row.id, 1, fmt)
    return file, await desk.services.blobs.get(file.sha256)


def _word(data: bytes) -> tuple[Document, str]:
    document = docx.Document(io.BytesIO(data))
    return document, "\n".join(paragraph.text for paragraph in document.paragraphs)


async def test_a_report_becomes_a_word_file_with_real_structure(desk: Desk) -> None:
    await _finish(desk, JobStatus.COMPLETE)

    file, data = await _export(desk, DeliverableKind.DOCUMENT, "report.md", REPORT.encode())

    document, text = _word(data)
    package = zipfile.ZipFile(io.BytesIO(data))
    notes = package.read("word/endnotes.xml").decode()
    assert (file.filename, file.notes) == ("report.docx", 2)
    assert [p.text for p in document.paragraphs if p.style and "Heading" in str(p.style.name)][
        :1
    ] == ["By depot"]
    assert document.tables[0].cell(1, 0).text == "Harrow Lane"
    assert len(document.element.body.findall(f".//{qn('w:endnoteReference')}")) >= 2
    assert "taken delivery of 120 electric buses" in notes
    assert "104 were in passenger service" in notes
    assert "https://velmora.example/1" in package.read("word/_rels/endnotes.xml.rels").decode()
    assert any(name.startswith("word/charts/") for name in package.namelist())
    assert "[^c" not in text
    assert "not complete" not in text.lower()


async def test_a_partial_result_says_so_inside_every_format(desk: Desk) -> None:
    await _finish(desk, JobStatus.PARTIAL, "The price of 2027 is not known.")
    row = await desk.services.deliverables.create(
        desk.job.id, DeliverableKind.DOCUMENT, "Buses", "report.md"
    )
    await desk.services.deliverables.write(desk.job.id, row.id, REPORT.encode())

    for fmt in ("docx", "html", "md"):
        file = await desk.services.deliverables.export(row.id, 1, fmt)
        data = await desk.services.blobs.get(file.sha256)
        text = _word(data)[1] if fmt == "docx" else data.decode()

        assert file.filename == f"report (partial result).{fmt}"
        assert "Partial result" in text
        assert "The price of 2027 is not known." in text


async def test_work_in_progress_is_a_draft(desk: Desk) -> None:
    _, data = await _export(desk, DeliverableKind.DOCUMENT, "report.md", REPORT.encode(), "md")

    assert data.decode().lstrip("> *").startswith("Draft")


async def test_slides_become_an_editable_deck_with_notes(desk: Desk) -> None:
    await _finish(desk, JobStatus.COMPLETE)

    file, data = await _export(desk, DeliverableKind.SLIDES, "deck.md", SLIDES.encode())

    deck = pptx.Presentation(io.BytesIO(data))
    [opening, figures] = deck.slides
    assert file.filename == "deck.pptx"
    assert opening.shapes.title.text == "Buses in service"
    assert figures.shapes.title.text == "Only 104 of 120 buses run"
    [sources] = [shape for shape in figures.shapes if shape.name == "Sources"]
    assert "Electric bus programme" in sources.text_frame.text
    spoken = figures.notes_slide.notes_text_frame
    assert spoken is not None
    assert spoken.text.startswith("Explain why the two figures differ.")
    assert "[2]" in spoken.text
    assert "104 were in passenger service" in spoken.text


async def test_a_workbook_gets_a_sheet_of_sources(desk: Desk) -> None:
    await _finish(desk, JobStatus.COMPLETE)
    book = openpyxl.Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.title = "Fleet"
    for row in (["Depot", "Buses"], ["Harrow Lane [^c2]", 104], ["Twice", "=B2*2"]):
        sheet.append(row)
    written = io.BytesIO()
    book.save(written)

    _, data = await _export(desk, DeliverableKind.SPREADSHEET, "fleet.xlsx", written.getvalue())

    result = openpyxl.load_workbook(io.BytesIO(data))
    parts = read_package(data)
    names = b"".join(part for path, part in parts.items() if path.startswith("xl/"))
    assert not re.search(rb"(?<! r):id=", names), "some programs look for no other name"
    assert result.sheetnames == ["Fleet", "Sources"]
    assert result["Fleet"]["A2"].value == "Harrow Lane [1]"
    assert result["Fleet"]["B2"].value == 104
    assert result["Fleet"]["B3"].value == "=B2*2"
    listed = " ".join(str(c.value) for line in result["Sources"].iter_rows() for c in line)
    assert "Audit" in listed
    assert "104 were in passenger service" in listed


async def test_a_table_keeps_its_cells_clean(desk: Desk) -> None:
    await _finish(desk, JobStatus.COMPLETE)

    file, data = await _export(
        desk, DeliverableKind.SPREADSHEET, "fleet.csv", b"Depot,Buses\nHarrow Lane,104[^c2]\n"
    )

    package = zipfile.ZipFile(io.BytesIO(data))
    assert file.filename == "fleet.zip"
    assert package.read("fleet.csv") == b"Depot,Buses\nHarrow Lane,104\n"
    assert "104 were in passenger service" in package.read("Sources.txt").decode()


async def test_locked_wording_survives_the_export(desk: Desk) -> None:
    await _finish(desk, JobStatus.COMPLETE)
    deliverables = desk.services.deliverables
    report = await desk.deliver(REPORT)
    person = (await desk.services.people.everyone())[0]
    settled = "The **board** decides, “as ever”, on 3 March."
    await deliverables.edit(
        desk.job.id, report, VersionCreate(text=f"{REPORT}\n{settled}\n", base_version=1), person
    )

    file = await deliverables.export(report, 2)

    _, text = _word(await desk.services.blobs.get(file.sha256))
    assert "The board decides, “as ever”, on 3 March." in text


async def test_an_unknown_format_names_the_known_ones(desk: Desk) -> None:
    with pytest.raises(Invalid, match="docx, pdf, html, md"):
        await _export(desk, DeliverableKind.DOCUMENT, "report.md", REPORT.encode(), "odt")


async def test_a_broken_chart_is_refused_when_it_is_written(desk: Desk) -> None:
    broken = "```chart\ntype: column\nDepot, Buses\nHarrow Lane, many\n```\n"

    with pytest.raises(Invalid, match="many"):
        await desk.deliver(broken)


async def test_a_picture_between_words_is_refused_when_it_is_written(desk: Desk) -> None:
    row = await desk.services.deliverables.create(
        desk.job.id, DeliverableKind.DOCUMENT, "Buses", "report.md"
    )

    with pytest.raises(Invalid, match="on a line of its own"):
        await desk.services.deliverables.write(
            desk.job.id, row.id, b"The depots ![Map](map.png) lie in the north."
        )


async def test_a_source_note_gives_the_day_on_the_readers_calendar(desk: Desk) -> None:
    """The sources were read at 09:00 UTC on 30 December, which is still the 29th in Honolulu."""
    await _finish(desk, JobStatus.COMPLETE)
    _, data = await _export(desk, DeliverableKind.DOCUMENT, "report.md", REPORT.encode(), "md")
    assert "read 30 December 2026" in data.decode()

    settings = await desk.services.preferences.get()
    there = settings.model_copy(update={"timezone": "Pacific/Honolulu"})
    await desk.services.preferences.put(there, "Owner")
    _, data = await _export(desk, DeliverableKind.DOCUMENT, "notes.md", REPORT.encode(), "md")
    assert "read 29 December 2026" in data.decode()
    assert "read 30 December 2026" not in data.decode()


def _dark_deck() -> bytes:
    deck = pptx.Presentation()
    ground = deck.slide_master.background.fill
    ground.solid()
    ground.fore_color.rgb = RGBColor(0x2B, 0x00, 0x40)
    deck.slides.add_slide(deck.slide_layouts[5]).shapes.title.text = "Sales"
    written = io.BytesIO()
    deck.save(written)
    return written.getvalue()


def test_what_is_added_to_a_dark_deck_can_be_read() -> None:
    label = Label("Partial result", "Not every requirement was met.", ["The price is missing"])
    data = finished_deck(_dark_deck(), SourceNotes({}, {}), label)
    sales, still_open = pptx.Presentation(io.BytesIO(data)).slides
    [status] = [shape for shape in sales.shapes if shape.name == "Status"]
    assert str(status.fill.fore_color.rgb) == "FFFFFF"
    assert str(still_open.background.fill.fore_color.rgb) == "FFFFFF"
    [added] = still_open.shapes
    for shape in (status, added):
        inks = {str(r.font.color.rgb) for p in shape.text_frame.paragraphs for r in p.runs}
        assert inks == {"1C1F24"}


def test_the_label_on_a_dark_page_can_be_read() -> None:
    writer = pypdf.PdfWriter()
    writer.add_blank_page(720, 540)
    written = io.BytesIO()
    writer.write(written)
    data = stamped(written.getvalue(), Label("Partial result", "Not every requirement.", []))
    page = pypdf.PdfReader(io.BytesIO(data)).pages[1]
    contents = page.get_contents()
    assert contents is not None
    commands = contents.get_data()
    assert commands.index(b"1 1 1 rg") < commands.index(b"Partial result")
