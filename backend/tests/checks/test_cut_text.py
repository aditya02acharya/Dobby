"""Text that is cut off in a workbook, as the reader would see it."""

import io

import openpyxl
import pytest
from openpyxl.styles import Alignment
from openpyxl.worksheet.worksheet import Worksheet

from dobby.checks.kinds.cut_text import _cut_off
from dobby.contract import CheckStatus, DeliverableKind

from .world import World, workbook

NAMES = {"A1": "Depot", "B1": "Buses", "A2": "Kestrel Road", "B2": 120}


def _sheet() -> Worksheet:
    book = openpyxl.load_workbook(io.BytesIO(workbook(NAMES)))
    return book.worksheets[0]


def test_a_name_in_a_column_of_the_usual_width_is_cut() -> None:
    assert list(_cut_off(_sheet())) == ["Costs!A2, “Kestrel Road”"]


def test_what_a_reader_sees_whole() -> None:
    wide, wrapped, free, small, joined = (_sheet() for _ in range(5))
    wide.column_dimensions["A"].width = 14
    wrapped["A2"].alignment = Alignment(wrap_text=True)
    free["B2"] = None
    small["A2"] = "Kestrel"
    joined.move_range("B2", cols=1)
    joined["C2"] = "Harrow"
    joined.merge_cells("A2:B2")
    assert not any(list(_cut_off(each)) for each in (wide, wrapped, free, small, joined))


@pytest.mark.parametrize(("way", "cut"), [("right", 0), ("left", 1)])
def test_text_runs_on_to_the_side_it_starts_from(way: str, cut: int) -> None:
    sheet = _sheet()
    sheet.move_range("A2:B2", cols=2)
    sheet["C2"].alignment = Alignment(horizontal=way)
    assert len(list(_cut_off(sheet))) == cut


def test_hidden_columns_and_turned_headings_are_not_cut() -> None:
    hidden, turned = _sheet(), _sheet()
    hidden.column_dimensions["A"].hidden = True
    turned["A2"].alignment = Alignment(text_rotation=90)
    assert not any(list(_cut_off(each)) for each in (hidden, turned))


@pytest.mark.parametrize(
    ("text", "width", "cut"),
    [
        ("किलोमीटर प्रति घंटे", 14, 0),  # its vowel signs take no room of their own
        ("ハロー通り車庫", 8, 1),  # each of its letters takes the room of two
        ("Depot ------------", 13, 0),
    ],
)
def test_the_width_of_other_letters(text: str, width: int, cut: int) -> None:
    sheet = _sheet()
    sheet["A2"] = text
    sheet.column_dimensions["A"].width = width
    assert len(list(_cut_off(sheet))) == cut


def test_a_width_given_for_several_columns_at_once() -> None:
    sheet = _sheet()
    sheet.move_range("A2:B2", cols=2)
    sheet.column_dimensions["A"].width = 20
    sheet.column_dimensions["A"].min, sheet.column_dimensions["A"].max = 1, 4
    assert list(_cut_off(sheet)) == []


async def test_it_is_a_check_of_workbooks(world: World) -> None:
    await world.job(clauses=["Lists the depots"])
    await world.deliver(workbook(NAMES), kind=DeliverableKind.SPREADSHEET, filename="fleet.xlsx")
    check = (await world.run())["text_not_cut_off"]
    assert check.status == CheckStatus.FAILED
    assert check.summary == "Costs!A2, “Kestrel Road”, is cut off by the cell beside it."
