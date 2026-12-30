"""Files that are not what they seem, or larger than anybody expected."""

import io
import time
import zipfile
from pathlib import Path

import openpyxl
import pytest

from dobby.contract import DeliverableKind
from dobby.core.config import Settings
from dobby.core.crypto import KeyRing
from dobby.core.errors import Forbidden, Invalid
from dobby.deliverables import Originals, Sites
from dobby.deliverables.passages import changes, compare, merge
from dobby.deliverables.words import previews, words_of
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

    restarted = Sites(Originals(services.database, services.blobs), services.clock, _keys(settings))

    restarted.check(token, "dlv_1", 1)
    with pytest.raises(Forbidden, match="expired"):
        restarted.check(token, "dlv_1", 2)


async def test_a_preview_does_not_open_at_another_installation(
    desk: Desk, settings: Settings, tmp_path: Path
) -> None:
    services = desk.services
    token = services.sites.token("dlv_1", 1)
    elsewhere = settings.model_copy(update={"key_file": tmp_path / "other" / "master.json"})
    other = Sites(Originals(services.database, services.blobs), services.clock, _keys(elsewhere))

    with pytest.raises(Forbidden, match="expired"):
        other.check(token, "dlv_1", 1)


def _keys(settings: Settings) -> KeyRing:
    return KeyRing(settings.key_file)
