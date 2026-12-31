"""Files that are not what they seem, or larger than anybody expected."""

import io
import time
import zipfile
from pathlib import Path

import openpyxl
import pytest
from openpyxl.worksheet.formula import ArrayFormula

from dobby.contract import DeliverableKind
from dobby.core.config import Settings
from dobby.core.crypto import KeyRing
from dobby.core.errors import Forbidden, Invalid
from dobby.core.ids import new_id
from dobby.deliverables import Originals, Sites
from dobby.deliverables.intake import Intake
from dobby.deliverables.passages import changes, compare, merge
from dobby.deliverables.words import previews, words_of
from dobby.sandbox.client import Sandbox
from dobby.sources.extraction.extractor import Extractor
from tests.support.buses import Desk
from tests.support.clock import FakeClock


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


async def test_a_cell_at_the_far_end_does_not_fill_the_memory() -> None:
    book = openpyxl.Workbook()
    book.worksheets[0]["A1"] = "near"
    book.worksheets[0]["XFD1048576"] = "far[^c1]"
    written = io.BytesIO()
    book.save(written)

    started = time.monotonic()
    words = await words_of(written.getvalue(), "far.xlsx", Extractor(FakeClock()))
    [preview] = previews(written.getvalue())

    assert words == "Sheet!A1: near\nSheet!XFD1048576: far[^c1]"
    assert preview.truncated
    assert time.monotonic() - started < 10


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
