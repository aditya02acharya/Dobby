"""Files that are not what they seem, or larger than anybody expected."""

import asyncio
import csv
import io
import os
import time
import zipfile
from pathlib import Path

import docx
import openpyxl
import pytest
from openpyxl.worksheet.formula import ArrayFormula

from dobby.contract import DeliverableKind
from dobby.core.config import Settings
from dobby.core.crypto import KeyRing
from dobby.core.errors import Forbidden, Invalid
from dobby.core.ids import new_id
from dobby.deliverables.exports import Original, export
from dobby.deliverables.exports.label import Label
from dobby.deliverables.exports.making import Making
from dobby.deliverables.exports.packages import TooMuchInside, read_package
from dobby.deliverables.intake import Intake
from dobby.deliverables.originals import Originals
from dobby.deliverables.passages import changes, compare, merge
from dobby.deliverables.sites import Sites
from dobby.deliverables.words import previews, words_of
from dobby.sandbox.client import Sandbox
from dobby.services import Services
from dobby.sources.extraction.extractor import Extractor
from tests.support.buses import Desk
from tests.support.clock import FakeClock
from tests.support.documents import zipped
from tests.support.rows import MOMENT


def _zip(path: str) -> bytes:
    written = io.BytesIO()
    with zipfile.ZipFile(written, "w") as archive:
        archive.writestr(path, "x")
    return written.getvalue()


@pytest.mark.parametrize("filename", ["a.docx", "a.pptx", "a.xlsx", "a.xlsm", "a.pdf", "a.zip"])
@pytest.mark.parametrize("data", [b"no such file", b"", _zip("a.txt")], ids=["words", "", "zip"])
async def test_a_file_must_be_what_its_name_says(desk: Desk, filename: str, data: bytes) -> None:
    if filename == "a.zip" and data.startswith(b"PK"):
        pytest.skip("That one is a zip.")
    deliverables = desk.services.deliverables
    row = await deliverables.create(desk.job.id, DeliverableKind.DOCUMENT, "Buses", filename)

    with pytest.raises(Invalid, match="Make it again"):
        await deliverables.write(desk.job.id, row.id, data)


def _office(body: bytes) -> bytes:
    written = io.BytesIO()
    with zipfile.ZipFile(written, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", b"<document>" + body + b"</document>")
    return written.getvalue()


_NOISE = os.urandom(2_000_000)  # so that it does not unpack to a hundred times its size


@pytest.mark.parametrize(
    ("filename", "data"),
    [
        ("a.zip", zipped({"index.html": "<p>Buses</p>", "zeros.bin": bytes(50_000_000)})),
        ("a.docx", _office(b"<p/>" * 13_000_000)),
        ("a.docx", _office(b"<p/>" * 13_000_000 + b"<!--" + _NOISE.hex().encode() + b"-->")),
        ("a.docx", _office(b"<p a='' b=''/>" * 4_000_000 + _NOISE.hex().encode())),
    ],
    ids=["site", "packed", "elements", "attributes"],
)
async def test_a_small_file_that_would_fill_the_memory_is_refused(
    desk: Desk, filename: str, data: bytes
) -> None:
    """The API reads it whole for whoever opens or downloads it."""
    deliverables = desk.services.deliverables
    row = await deliverables.create(desk.job.id, DeliverableKind.DOCUMENT, "Buses", filename)
    assert len(data) < 3_000_000
    with pytest.raises(TooMuchInside, match="Split it, leave something out"):
        await deliverables.write(desk.job.id, row.id, data)


@pytest.mark.parametrize("label", [None, Label("Partial", "Partly done.", [])])
def test_nor_is_one_opened_that_was_stored_before(label: Label | None) -> None:
    data = _office(b"<p/>" * 13_000_000)
    original = Original(DeliverableKind.DOCUMENT, "Buses", "a.docx", data, "", MOMENT, label=label)
    with pytest.raises(TooMuchInside):
        export(original, "docx")


@pytest.mark.parametrize(
    "files",
    [
        {"word/document.xml": b"<a/>", "word/main.bin": b"\xef\xbb\xbf <a>" + b"<p/>" * 13_000_000},
        {"word/document.xml": b"<!DOCTYPE a><a>" + b"&x;" * 13_000_000 + b"</a>"},
        {"word/document.xml": b'<?xml version="1.0" encoding="UTF-7"?>+ADw-a/+AD4-'},
    ],
    ids=["name", "entities", "encoding"],
)
def test_nor_one_that_hides_its_size(files: dict[str, bytes]) -> None:
    """Our libraries read each of them. The noise keeps it below a hundred times its size."""
    noise = {"word/media/a.png": b"\x89PNG" + _NOISE}
    with pytest.raises(Invalid):
        read_package(zipped({"[Content_Types].xml": b"<Types/>"} | files | noise))


def test_a_list_of_a_hundred_thousand_rows_is_still_taken() -> None:
    cells = "".join(f'<c r="A{n}" s="1"><v>{n * 7}</v></c>' for n in range(1_000_000))
    sheet = {"xl/worksheets/sheet1.xml": cells.encode()}
    assert read_package(zipped({"[Content_Types].xml": b"<Types/>"} | sheet))


async def test_large_sites_do_not_pile_up_in_memory(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    deliverables, sites = desk.services.deliverables, desk.services.sites
    monkeypatch.setattr("dobby.deliverables.sites._KEPT_BYTES", 5_000)
    ids = []
    for size in (10, 20, 9_000):
        row = await deliverables.create(desk.job.id, DeliverableKind.DESIGN, "Buses", "a.zip")
        page = zipped({"index.html": "<p>Buses</p>", "x.txt": "x" * size})
        await deliverables.write(desk.job.id, row.id, page)
        ids.append(row.id)
    first = await sites.open(ids[0], 1)
    second = await sites.open(ids[1], 1)
    assert await sites.open(ids[0], 1) is first
    large = await sites.open(ids[2], 1)
    assert await sites.open(ids[2], 1) is large  # alone, however large it is

    held = []

    def reading(data: bytes) -> dict[str, bytes]:
        held.append(sites._size)
        return read_package(data)

    monkeypatch.setattr("dobby.deliverables.sites.read_package", reading)
    assert await sites.open(ids[1], 1) is not second
    assert held == [0]  # the large one had gone before the next was read


_LABEL = Label("Partial", "Partly done.", [])


def _original(name: str, data: bytes) -> Original:
    return Original(DeliverableKind.DOCUMENT, "Buses", name, data, "", MOMENT, label=_LABEL)


def _word_file(paragraphs: int) -> bytes:
    written = io.BytesIO()
    docx.Document().save(written)
    files = read_package(written.getvalue())
    files["word/document.xml"] = files["word/document.xml"].replace(
        b"<w:body>",
        b"<w:body>"
        + b"".join(
            b"<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % os.urandom(8).hex().encode()
            for _ in range(paragraphs)
        ),
    )
    return zipped(files)


async def test_a_huge_file_holds_up_nobody(services: Services) -> None:
    """It took all of the API with it for as long as it needed."""
    originals = Originals(services.database, services.blobs, services.looks)
    huge = asyncio.create_task(originals.export(_original("a.docx", _word_file(400_000)), "docx"))
    await asyncio.sleep(0.5)
    page = await originals.export(_original("a.html", b"<p>Buses</p>"), "html")
    assert b"Partly done." in page.data
    assert not huge.done()
    assert len((await huge).data) > 100_000


async def test_a_file_that_takes_too_much_is_said_to(services: Services) -> None:
    huge = _original("a.docx", _word_file(400_000))
    with pytest.raises(Invalid, match=r"^a\.docx could not be made, because it takes more"):
        await Making(seconds=2).make(huge, "docx")


async def test_a_huge_file_that_is_wanted_again_and_again_holds_up_nobody() -> None:
    """Somebody in a hurry taps three times, and somebody else wants one page."""
    making, huge = Making(), _original("a.docx", _word_file(400_000))
    taps = [asyncio.create_task(making.make(huge, "docx")) for _ in range(3)]
    await asyncio.sleep(0.5)
    page = await making.make(_original("a.html", b"<p>Buses</p>"), "html")
    assert b"Partly done." in page.data
    assert not any(each.done() for each in taps)
    for each in taps:
        each.cancel()
    await asyncio.gather(*taps, return_exceptions=True)


async def test_a_file_that_our_libraries_stumble_over_is_said_to_be_damaged(
    services: Services,
) -> None:
    originals = Originals(services.database, services.blobs, services.looks)
    unlisted = _original("a.docx", _office(b"<p/>"))
    with pytest.raises(Invalid, match="something in it is damaged"):
        await originals.export(unlisted, "docx")
    with pytest.raises(Invalid, match=r"^The PDF could not be made: something in it is damaged"):
        await originals.labelled(b"%PDF-1.7 and nothing else", _LABEL)


async def test_why_a_file_was_not_handed_out_is_told_as_it_was_found(services: Services) -> None:
    originals = Originals(services.database, services.blobs, services.looks)
    with pytest.raises(Invalid, match="Split it, leave something out"):
        await originals.export(_original("a.docx", _office(b"<p/>" * 13_000_000)), "docx")


async def test_a_cell_at_the_far_end_does_not_fill_the_memory() -> None:
    book = openpyxl.Workbook()
    book.worksheets[0]["A1"] = "near"
    book.worksheets[0]["XFD1048576"] = "far[^c1]"
    written = io.BytesIO()
    book.save(written)

    started = time.monotonic()
    words = await words_of(written.getvalue(), "far.xlsx", Extractor(FakeClock()))
    [preview] = previews(written.getvalue(), "far.xlsx")

    assert words == "Sheet!A1: near\nSheet!XFD1048576: far[^c1]"
    assert preview.truncated
    assert time.monotonic() - started < 10


def test_a_table_for_another_program_is_shown_in_cells() -> None:
    [semicolons] = previews('\ufeffDepot;Cost\n"Harrow; Lane";1,5[^c2]\n'.encode(), "fleet.csv")
    [tabs] = previews(b"Depot\tCost\nHarrow, Lane\t2\n", "fleet.tsv")
    [long] = previews(b"a,b\n" * 300_000, "long.csv")

    assert semicolons.name == "fleet"
    assert semicolons.rows == [["Depot", "Cost"], ["Harrow; Lane", "1,5"]]
    assert tabs.rows[1] == ["Harrow, Lane", "2"]
    assert (len(long.rows), long.truncated) == (200, True)


@pytest.mark.parametrize(
    "data", [b"", b"\xff\xfe\x00", b"x" * 200_000], ids=["", "no text", "cell"]
)
def test_what_is_no_table_has_no_cells(data: bytes) -> None:
    usual = csv.field_size_limit(131_072)
    try:
        assert previews(data, "a.csv") == []
    finally:
        csv.field_size_limit(usual)


def test_a_change_in_a_long_table_is_found_quickly() -> None:
    before = "".join(f"row {number},{number * 7}\n" for number in range(40_000))
    after = before.replace("row 500,", "row x,").replace("row 39000,", "row y,")

    started = time.monotonic()
    written = changes(before, after).written
    parts = compare(before, after)
    merged = merge(before, after, f"{before}one more\n")

    assert written == ["row x,3500", "row y,273000"]
    assert "".join(part.after for part in parts) == after
    assert merged.text == f"{after}one more\n"
    assert time.monotonic() - started < 20  # it took minutes


@pytest.mark.parametrize("token", ["", "²-x", f"{'9' * 5_000}-x", "1-é", "99999999999-" + "a" * 43])
async def test_a_made_up_token_opens_nothing(desk: Desk, token: str) -> None:
    with pytest.raises(Forbidden, match="expired"):
        desk.services.sites.check(token, "dlv_1", 1)


async def test_a_preview_outlives_a_restart(desk: Desk, settings: Settings) -> None:
    """A second process, or the same one started again, reads the same master key."""
    services = desk.services
    token = services.sites.token("dlv_1", 1)

    restarted = Sites(
        Originals(services.database, services.blobs, services.looks),
        services.clock,
        _keys(settings),
    )

    restarted.check(token, "dlv_1", 1)
    with pytest.raises(Forbidden, match="expired"):
        restarted.check(token, "dlv_1", 2)


async def test_a_preview_does_not_open_at_another_installation(
    desk: Desk, settings: Settings, tmp_path: Path
) -> None:
    services = desk.services
    token = services.sites.token("dlv_1", 1)
    elsewhere = settings.model_copy(update={"key_file": tmp_path / "other" / "master.json"})
    other = Sites(
        Originals(services.database, services.blobs, services.looks),
        services.clock,
        _keys(elsewhere),
    )

    with pytest.raises(Forbidden, match="expired"):
        other.check(token, "dlv_1", 1)


def _keys(settings: Settings) -> KeyRing:
    return KeyRing(settings.key_file)


async def test_a_formula_without_a_stored_result_is_shown_and_not_left_out() -> None:
    """A reader told only of filled cells would think that the total is missing."""
    workbook = openpyxl.Workbook()
    sheet = workbook.create_sheet("Costs", 0)
    for line in (["Depot", "Buses"], ["North", 12], ["Total", "=SUM(B2:B2)"]):
        sheet.append(line)
    written = io.BytesIO()
    workbook.save(written)
    words = await words_of(written.getvalue(), "costs.xlsx", Extractor(FakeClock()))
    assert "Costs!B2: 12" in words
    assert "Costs!B3: =SUM(B2:B2) (not calculated yet)" in words


async def test_an_array_formula_is_shown_as_it_was_typed() -> None:
    workbook = openpyxl.Workbook()
    sheet = workbook.create_sheet("Costs", 0)
    sheet["A1"] = ArrayFormula("A1:A2", "=B1:B2*2")
    written = io.BytesIO()
    workbook.save(written)
    words = await words_of(written.getvalue(), "costs.xlsx", Extractor(FakeClock()))
    assert words == "Costs!A1: =B1:B2*2 (not calculated yet)"


async def test_a_formula_that_shows_nothing_on_purpose_is_not_called_uncalculated() -> None:
    """A program has worked the others out, so the empty result is what the sheet should show."""
    workbook = openpyxl.Workbook()
    sheet = workbook.create_sheet("Costs", 0)
    sheet.append([12, "=A1*2", '=IF(A1=12,"",A1)'])
    written = io.BytesIO()
    workbook.save(written)
    calculated = io.BytesIO()
    with zipfile.ZipFile(written) as before, zipfile.ZipFile(calculated, "w") as after:
        for name in before.namelist():
            part = before.read(name)
            after.writestr(name, part.replace(b"<f>A1*2</f><v></v>", b"<f>A1*2</f><v>24</v>"))
    words = await words_of(calculated.getvalue(), "costs.xlsx", Extractor(FakeClock()))
    assert words == "Costs!A1: 12\nCosts!B1: 24"


@pytest.mark.parametrize("sheet", ["Costs", "Five years", "Bob's sums"])
async def test_a_workbook_gets_its_results_whatever_its_sheets_are_called(
    sandbox_client: Sandbox, sheet: str
) -> None:
    book = openpyxl.Workbook()
    book.worksheets[0].title = sheet
    book.worksheets[0].append([20, 22, "=A1+B1"])
    written = io.BytesIO()
    book.save(written)
    job = new_id("job")
    await sandbox_client.put(job, "sums.xlsx", written.getvalue())

    made = await Intake(sandbox_client).collect(job, "sums.xlsx")

    assert f"{sheet}!C1: 42" in await words_of(made.data, "sums.xlsx", Extractor(FakeClock()))
