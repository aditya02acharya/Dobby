"""Texts and files that are unusual but allowed. No citation and no word of them may get lost."""

import io
import re
import zipfile
from collections.abc import Mapping
from datetime import UTC, datetime

import docx
import openpyxl
import pptx
import pypdf
import pytest
from openpyxl.chart import BarChart, Reference
from openpyxl.worksheet.table import Table
from PIL import Image

from dobby.contract import ClaimKind, DeliverableKind, JobStatus, Located, SourceKind, Support
from dobby.deliverables.exports import Exported, Original, export
from dobby.deliverables.exports.label import Label, label_for
from dobby.deliverables.exports.notes import SourceNotes
from dobby.deliverables.exports.stamped import stamped
from dobby.deliverables.passages import changes
from dobby.evidence.records import ClaimRecord
from dobby.store.tables import ClaimRow, EvidenceRow, SourceRow
from tests.support.documents import pdf

MOMENT = datetime(2026, 12, 30, 9, tzinfo=UTC)
DOCUMENT, SLIDES = DeliverableKind.DOCUMENT, DeliverableKind.SLIDES


def _source(number: int, title: str, url: str = "https://velmora.example/") -> SourceRow:
    return SourceRow(
        id=f"src_{number}",
        job_id="job_1",
        number=number,
        kind=SourceKind.WEB,
        title=title,
        url=url,
        retrieved_at=MOMENT,
        sha256="0" * 64,
        text_sha256="0" * 64,
    )


def _claim(number: int) -> ClaimRecord:
    row = ClaimRow(
        id=f"clm_{number}",
        job_id="job_1",
        number=number,
        text=f"Claim {number}",
        kind=ClaimKind.FINDING,
        created_at=MOMENT,
    )
    passage = EvidenceRow(
        claim_id=row.id,
        source_id=f"src_{number}",
        quote=f"the words of passage {number}",
        located=Located.EXACT,
        support=Support.SUPPORTED,
    )
    return ClaimRecord(row, [passage])


CLAIMS = {number: _claim(number) for number in range(1, 8)}
SOURCES = {f"src_{number}": _source(number, f"Source {number}") for number in CLAIMS}


def _png() -> bytes:
    written = io.BytesIO()
    Image.new("RGB", (200, 100), "teal").save(written, "PNG")
    return written.getvalue()


def _export(
    data: str | bytes,
    fmt: str,
    kind: DeliverableKind = DOCUMENT,
    *,
    filename: str = "report.md",
    text: str = "",
    sources: Mapping[str, SourceRow] = SOURCES,
    label: Label | None = None,
    locked: list[str] | None = None,
) -> Exported:
    return export(
        Original(
            kind=kind,
            title="Buses",
            filename=filename,
            data=data if isinstance(data, bytes) else data.encode(),
            text=data if isinstance(data, str) else text,
            written_at=MOMENT,
            claims=CLAIMS,
            sources=sources,
            pictures={"map.png": _png()},
            label=label,
            locked=locked or [],
        ),
        fmt,
    )


def _shown(file: Exported) -> str:
    """All text of the file, whichever part it is in."""
    if not zipfile.is_zipfile(io.BytesIO(file.data)):
        return file.data.decode()
    package = zipfile.ZipFile(io.BytesIO(file.data))
    if texts := [name for name in package.namelist() if name.endswith(".md")]:
        return package.read(texts[0]).decode()
    parts = [package.read(name).decode() for name in package.namelist() if name.endswith(".xml")]
    return "\n".join(
        "".join(re.findall(r"<(?:\w+:)?[tv](?: [^>]*)?>([^<]*)<", part)) for part in parts
    )


# Each has a citation where the writer of a format could overlook it.
TEXTS = {
    "a picture with its citation": "![Map of depots](map.png)[^c3]",
    "a citation in a description": "![Map of depots[^c3]](map.png)",
    "a block of HTML": "<div>Map of depots &amp; roads[^c3]</div>",
    "an attribute": "Map of depots <span title='x[^c3]'>here</span>.",
    "the data of a chart": "```chart\ntitle: Map of depots\nDepot, Buses[^c3]\nQuay, 5\n```",
    "a table in a list": "- item\n\n  | A | B |\n  |---|---|\n  | Map of depots | 5[^c3] |",
    "words to send": "```copy\nMap of depots[^c3]\n```",
    "a line separator": "One\u2028two\n\n```chart\ntitle: T\nA, B\nx, 5\n```\n\nMap of depots[^c3]",
}


@pytest.mark.parametrize("text", TEXTS.values(), ids=TEXTS)
@pytest.mark.parametrize("fmt", ["docx", "html", "md", "pptx"])
def test_a_citation_is_kept_wherever_it_stands(text: str, fmt: str) -> None:
    kind = SLIDES if fmt == "pptx" else DOCUMENT

    file = _export(f"# Buses\n\n---\n\n## Depots\n\n{text}\n", fmt, kind)

    assert file.notes == 1
    shown = _shown(file)
    assert "Map of depots" in shown
    assert "the words of passage 3" in shown
    assert "[^c" not in shown
    assert "⸨" not in shown


def test_words_to_send_are_words_and_keep_their_lines() -> None:
    text = "```copy\nSubject: *Keys*\n\nDear Ines,\nthe keys are ready.\n```\n\n```\ncode\n```"

    word = docx.Document(io.BytesIO(_export(text, "docx").data))
    page = _export(text, "html").data.decode()

    written = [(each.text, each.style and each.style.name) for each in word.paragraphs]
    assert ("code", "Code Block") in written
    usual = {style for words, style in written if words.startswith(("Subject", "Dear"))}
    assert "Code Block" not in usual
    assert "Subject: *Keys*" in [words for words, _ in written]
    assert "Dear Ines,\nthe keys are ready." in [words for words, _ in written]
    assert "Dear Ines,<br>the keys are ready." in page


def test_a_cited_picture_is_still_shown() -> None:
    word = _export(TEXTS["a picture with its citation"], "docx")
    page = _export(TEXTS["a picture with its citation"], "html")

    assert "word/media/image1.png" in zipfile.ZipFile(io.BytesIO(word.data)).namelist()
    assert b'<img src="data:image/png' in page.data


def test_a_comment_in_the_text_may_hold_an_old_citation() -> None:
    assert _export("Buses[^c1].\n\n<!-- was: 5[^c2] -->\n", "docx").notes == 1


def test_a_source_that_only_the_speaker_names_is_listed() -> None:
    deck = "# Buses\n\n---\n\n## Now\n\nWords\n\nNotes:\n\n- First this[^c1]\n- Then that[^c2]\n"

    file = _export(deck, "pptx", SLIDES)

    spoken = pptx.Presentation(io.BytesIO(file.data)).slides[1].notes_slide.notes_text_frame
    assert spoken is not None
    assert "the words of passage 1" in spoken.text
    assert "the words of passage 2" in spoken.text


@pytest.mark.parametrize("fmt", ["docx", "html", "md", "pptx"])
def test_what_a_website_calls_itself_cannot_break_the_file(fmt: str) -> None:
    odd = {"src_1": _source(1, "Bad \x01 title\x0b", "javascript:alert(1)")}
    label = label_for(JobStatus.PARTIAL, [{"text": "The price\x02 is open."}])

    file = _export("Buses[^c1]", fmt, SLIDES if fmt == "pptx" else DOCUMENT, sources=odd)
    labelled = _export("Buses[^c1]", fmt, SLIDES if fmt == "pptx" else DOCUMENT, label=label)

    assert "Bad  title" in _shown(file)
    assert "javascript:" not in _shown(file)
    assert "The price is open." in _shown(labelled)


LOCKED = """# Buses

The city has **120 buses**[^c1], see [the audit](http://x.y/z) & more.

```chart
type: column
title: Buses by depot
source: [^c3]
Depot, Delivered
Harrow Lane, 1234.5
```

*Emphasis over
two lines* ends. Notes: something.
"""


@pytest.mark.parametrize("fmt", ["docx", "html", "md", "pptx"])
def test_any_line_a_person_settled_can_be_delivered(fmt: str) -> None:
    text = f"{LOCKED}\nNotes: Say hello first.\n" if fmt == "pptx" else LOCKED

    for passage in changes("", text).written:
        _export(text, fmt, SLIDES if fmt == "pptx" else DOCUMENT, locked=[passage])


def _saved(document: object) -> bytes:
    written = io.BytesIO()
    document.save(written)  # ty: ignore[missing-attribute]
    return written.getvalue()


def test_markers_all_over_a_word_file_become_numbers() -> None:
    document = docx.Document()
    cut = document.add_paragraph("Body 1[^")  # Word cuts text wherever the language changes
    cut.add_run("c1")
    cut.add_run("] goes on")
    document.sections[0].header.paragraphs[0].text = "Head[^c2]"
    document.sections[0].footer.paragraphs[0].text = "Foot[^c3]"

    file = _export(_saved(document), "docx", filename="report.docx", text="Body 1[^c1] goes on")

    made = docx.Document(io.BytesIO(file.data))
    assert file.notes == 3
    assert made.paragraphs[0].text == "Body 1 [1] goes on"
    assert "[2]" in made.sections[0].header.paragraphs[0].text
    assert "[3]" in made.sections[0].footer.paragraphs[0].text


def test_markers_all_over_a_workbook_become_numbers() -> None:
    book = openpyxl.Workbook()
    sheet = book.worksheets[0]
    for row in (["Depot", "Cost[^c1]"], ["Quay", 5], ["Lane", 7]):
        sheet.append(row)
    sheet.add_table(Table(displayName="Costs", ref="A1:B3"))
    chart = BarChart()
    chart.title = "Costs[^c2]"
    chart.add_data(Reference(sheet, min_col=2, min_row=1, max_row=3), titles_from_data=True)
    sheet.add_chart(chart, "E2")
    sheet.oddHeader.center.text = "Costs[^c3]"

    file = _export(
        _saved(book),
        "xlsx",
        DeliverableKind.SPREADSHEET,
        filename="costs.xlsx",
        text="Sheet!B1: Cost[^c1]",
    )

    package = zipfile.ZipFile(io.BytesIO(file.data))
    parts = [package.read(name).decode() for name in package.namelist() if name.endswith(".xml")]
    made = openpyxl.load_workbook(io.BytesIO(file.data))["Sheet"]
    assert file.notes == 3
    assert not any("[^c" in part for part in parts)
    # Excel repairs a workbook, and drops the table, when these two are not the same.
    assert made.tables["Costs"].tableColumns[1].name == made["B1"].value == "Cost [1]"


def test_a_number_inside_a_drawing_stays_inside_it() -> None:
    page = "<body><svg><text>120[^c1]</text></svg><p>104[^c1]</p></body>"

    file = _export(page, "html", filename="page.html")

    assert b"<svg><text>120 [1]</text></svg>" in file.data
    assert b'104<sup><a id="ref-1"' in file.data


def test_a_pdf_says_what_its_font_cannot_write() -> None:
    label = Label(
        "Partial result",
        "Not every requirement was met.",
        ["Prix élevé", "Čapek, Łódź", "Ціна", "価格"],
    )

    first = pypdf.PdfReader(io.BytesIO(stamped(pdf("Buses"), label))).pages[0].extract_text()

    assert "Prix élevé" in first
    assert "Capek, Lódz" in first
    assert "2 more" in first
    assert "?" not in first


def test_a_plain_text_and_a_website_keep_their_citations() -> None:
    """The formats that are handed out as they were written, with the notes added."""
    note = "the words of passage 3"

    text = _export("Map of depots[^c3].\n", "txt", filename="notes.txt")

    assert text.notes == 1
    assert note in text.data.decode()
    assert "[^c" not in text.data.decode()

    pages = io.BytesIO()
    with zipfile.ZipFile(pages, "w") as archive:
        archive.writestr("index.html", "<h1>Buses</h1><p>Map of depots[^c3]</p>")
        archive.writestr("depots/index.html", "<p>All depots[^c1]</p>")
        archive.writestr("style.css", "p { margin: 0 }")
    site = zipfile.ZipFile(io.BytesIO(_export(pages.getvalue(), "zip", filename="site.zip").data))

    start, depots = site.read("index.html").decode(), site.read("depots/index.html").decode()
    assert note in start
    assert "the words of passage 1" in depots, "each page explains its own notes"
    assert "[^c" not in start + depots
    assert site.read("style.css") == b"p { margin: 0 }"


def test_an_open_question_says_what_would_settle_it() -> None:
    open_question = ClaimRow(
        id="clm_9",
        job_id="job_1",
        number=9,
        text="Whether the depot opens in 2027",
        kind=ClaimKind.UNKNOWN,
        working="the council's decision of March 2027.",
        created_at=MOMENT,
    )
    notes = SourceNotes({9: ClaimRecord(open_question, [])}, SOURCES)

    assert notes.note(9).text == (
        "Open question: no source settles this. What would settle it: the council's decision "
        "of March 2027."
    )


def test_a_passage_below_the_title_of_its_file_does_not_name_it_twice() -> None:
    record = _claim(1)
    record.evidence[0].locator = "Source 1"
    note = SourceNotes({1: record}, SOURCES).note(1)
    assert note.text.count("Source 1") == 1
    record.evidence[0].locator = "Price"
    assert ", Price" in SourceNotes({1: record}, SOURCES).note(1).text


def test_a_calculation_over_a_file_names_the_file() -> None:
    largest = ClaimRow(
        id="clm_9", job_id="job_1", number=9, text="The largest amount is 7,498.50.",
        kind=ClaimKind.CALCULATION, working="SELECT max(amount) FROM orders = 7498.5",
        guesses=["A"], created_at=MOMENT,
    )  # fmt: skip
    notes = SourceNotes({9: ClaimRecord(largest, [])}, {}, {"A": "shop.sqlite"})

    assert notes.note(9).text == (
        "Calculated from shop.sqlite: SELECT max(amount) FROM orders = 7498.5."
    )
