"""How much of the material was read, from what a model was sent."""

from typing import Any

import pytest

from dobby.contract import Receipt
from dobby.sources.coverage import LOOKED, SHOWN, readings
from dobby.sources.material_rows import items_of
from dobby.store.tables import FileRow, MaterialPartRow
from tests.support import documents
from tests.support.rows import MOMENT, job_file, job_row
from tests.tools.test_material import zipped


@pytest.fixture
async def read(services):
    """Add a file to a job, say what was shown of it, and hear what that makes."""

    async def add(
        name: str,
        data: bytes,
        *shown: tuple[int, int],
        how: str = SHOWN,
        receipt: Receipt | None = None,
        members: tuple[str, ...] = ("",),
        **changes: Any,
    ):
        file = await services.files.intake(name, data)
        async with services.database.session() as session:
            job = job_row()
            session.add(job)
            await session.flush()
            session.add(job_file(job.id, file.id, name))
            row = await session.get_one(FileRow, file.id)
            row.receipt = (receipt or Receipt()).model_dump(mode="json")
            for key, value in ({"note": ""} | changes).items():
                setattr(row, key, value)
            for member in members:
                session.add_all(
                    MaterialPartRow(
                        job_id=job.id, file_id=file.id, member=member, start=start, end=end,
                        how=how, at=MOMENT,
                    )
                    for start, end in shown
                )  # fmt: skip
        if any(members):
            for member in members:
                await services.sources.add_member(job.id, file.id, member)
        elif file.readable:
            await services.sources.add_file(job.id, file.id)
        async with services.database.session() as session:
            items = await items_of(session, job.id)
            return (await readings(session, job.id, items))["A"]

    return add


PAGES = [
    f"Page {n} says that the line has {n} stops and runs every ten minutes." for n in (1, 2, 3)
]


async def starts(services, data: bytes) -> list[int]:
    file = await services.files.intake("starts.pdf", data)
    async with services.database.session() as session:
        row = await session.get_one(FileRow, file.id)
        return [each["start"] for each in row.outline]


async def test_pages_are_counted_only_when_all_of_them_was_shown(services, read) -> None:
    data = documents.pdf(*PAGES)
    _, second, third = await starts(services, data)
    whole = await read("a.pdf", data, (0, 10_000))
    assert (whole.coverage.words, whole.is_complete) == ("All 3 pages", True)
    two = await read("b.pdf", data, (0, 40), (40, third - 1))
    assert (two.coverage.words, two.coverage.shown) == ("Pages 1 to 2 of 3", 2)
    assert two.unread == "Page 3 of A"
    part = await read("c.pdf", data, (0, second + 20))
    assert part.coverage.words == "Page 1 of 3"
    within = await read("e.pdf", data, (third + 5, third + 20))
    assert (within.coverage.words, within.unread) == ("Part of page 3", "Most of A")
    nothing = await read("d.pdf", data)
    assert (nothing.coverage.words, nothing.unread) == ("", "A")


async def test_a_scanned_page_counts_once_somebody_has_looked_at_it(services, read) -> None:
    data = documents.pdf(PAGES[0], "", PAGES[2])
    receipt = Receipt(unit="page", total=3, missing=[{"text": "Page 2 is a scan."}])
    read_text = await read("a.pdf", data, (0, 10_000), receipt=receipt)
    assert read_text.unread == "Page 2 of A"
    assert read_text.coverage.words == "Pages 1 and 3 of 3"
    looked = await read("b.pdf", data, (1, 3), how=LOOKED, receipt=receipt)
    assert looked.is_complete


async def test_a_share_of_a_long_text_is_said_as_about(read) -> None:
    text = "".join(f"line {n:04}\n" for n in range(1_000)).encode()
    receipt = Receipt(unit="line", total=1_000)
    some = await read("code.py", text, (0, 4_000), receipt=receipt)
    assert some.coverage.words == "About 400 of 1,000 lines"
    assert some.coverage.shown == 400
    whole = await read("more.py", text, (0, 6_000), (5_000, 10_000), receipt=receipt)
    assert (whole.coverage.words, whole.is_complete) == ("All 1,000 lines", True)


async def test_a_text_that_dobby_read_in_part_is_never_complete(read) -> None:
    receipt = Receipt(unit="row", total=2_000_000, missing=[{"text": "Dobby read 300 rows."}])
    rows = await read("rows.csv", b"a,b\n1,2\n", (0, 10_000), receipt=receipt)
    assert rows.coverage.words == "All that Dobby could read"
    assert not rows.is_complete


async def test_files_of_a_project_are_counted_by_name(read) -> None:
    receipt = Receipt(unit="file", total=214)
    data = zipped(a_dot_py="a = 1\n", b_dot_py="b = 1\n", c_dot_py="c = 1\n" * 900)
    members = ("a.py", "b.py", "c.py")
    some = await read("shop.zip", data, (0, 6), members=members[:2], receipt=receipt)
    assert some.coverage.words == "2 of 214 files"
    assert some.unread == "212 files of A"
    part = await read("shop.zip", data, (0, 6), members=members, receipt=receipt)
    assert part.coverage.words == "2 of 214 files, and part of 1 more"
    only = await read("shop.zip", data, (0, 6), members=members[2:], receipt=receipt)
    assert only.coverage.words == "Part of 1 file out of 214"
    of_three = Receipt(unit="file", total=3)
    begun = await read("shop.zip", data, (0, 6), members=members, receipt=of_three)
    assert (begun.is_complete, begun.unread) == (False, "1 file of A")
    whole = await read("shop.zip", data, (0, 10_000), members=members, receipt=of_three)
    assert (whole.is_complete, whole.coverage.words) == (True, "All 3 files")


async def test_what_stands_before_the_first_page_is_part_of_it(services, read) -> None:
    outline = [{"start": 30, "label": "page 1"}, {"start": 60, "label": "page 2"}]
    part = await read("a.pdf", documents.pdf(*PAGES), (0, 20), outline=outline)
    assert part.coverage.words == "Part of page 1"


async def test_the_text_of_a_database_is_not_its_rows(read) -> None:
    receipt = Receipt(what="SQLite database, 1 table, 5,000 rows", unit="table", total=1)
    seen = await read("shop.txt", b"## Table orders, 5,000 rows", (0, 10_000), receipt=receipt)
    assert seen.coverage.words == "The names of its tables and columns"
    assert (seen.coverage.shown, seen.unread) == (0, "The rows of A")
