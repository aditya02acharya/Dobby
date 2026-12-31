"""Numbers and dates in rows of a CSV file, where a comma separates values."""

import pytest

from dobby.evidence.figures import dates, figures
from dobby.evidence.guards import figure_warnings
from dobby.evidence.working import working_warnings


def _texts(text: str) -> list[str]:
    return [each.text for each in figures(text)]


@pytest.mark.parametrize(
    ("text", "numbers"),
    [
        ("2026-Q3,Harrow Lane,110,40,24", ["110", "40", "24"]),
        ("110,40,24", ["110", "40", "24"]),
        ("depot,buses,parked\nHarrow,110,400\n2026-10-05,120,500", ["110", "400", "120", "500"]),
        ('"Harrow Lane, north","1,234",5', ["1,234", "5"]),
        ("Harrow,12,-14", ["12", "-14"]),
        ("Harrow;1.234,5;7", ["1.234,5", "7"]),
        ("Monat;Umsatz\nJan;1.234,56\nFeb;2.345,67", ["1.234,56", "2.345,67"]),
        ("Nord;Harrow Street 5,Haus;3,5;4,5", ["5", "3,5", "4,5"]),
        ("Mumbai\tFort,South\t12,34,567", ["12,34,567"]),
        ("month,buses\r\nJan,24\r\nFeb,31\r\n", ["24", "31"]),
        ("month,buses\nJan,24\nFeb,31", ["24", "31"]),
        ("May\t24\t31\nJun\t25\t30", ["24", "31", "25", "30"]),
        ("Buses,5\nMiles,7", ["5", "7"]),
    ],
)
def test_values_of_a_row(text: str, numbers: list[str]) -> None:
    assert _texts(text) == numbers


@pytest.mark.parametrize(
    "number", ["1,234", "1,234,567.8", "12,34,567", "1.234,5", "1,5", "1\u202f234,5"]
)
def test_a_comma_inside_a_number_of_a_sentence(number: str) -> None:
    assert _texts(f"In May, after a long wait, {number} came") == [number]
    assert _texts(number) == [number]


def test_a_sentence_that_goes_on_after_a_number_is_no_row() -> None:
    """What stands before a marker often ends so: "It costs 13,925 euros,[^c1] and"."""
    assert _texts("It costs about 13,925 euros,") == ["13,925 euros"]
    assert _texts("Harrow,110,") == ["110"]


def test_a_column_of_numbers_is_not_a_table() -> None:
    assert _texts("1,234\n5,678") == ["1,234", "5,678"]


def test_dates_in_rows() -> None:
    [quarter] = dates("2026-Q3,Harrow Lane,110")
    assert quarter.agrees(dates("Q3 2026")[0])
    assert [each.text for each in dates("year,buses\n2026,110")] == ["2026"]


def test_a_moment_as_programs_write_it() -> None:
    [moment] = dates("2026-01-31T10:00:00Z,5,6")
    assert moment.agrees(dates("31 January 2026")[0])
    assert _texts("2026-01-31T10:00:00Z,5,6") == ["5", "6"]


def test_a_date_goes_on_after_the_end_of_a_line() -> None:
    assert [each.text for each in dates("It opened on 24\nFebruary 2026.")] == ["24\nFebruary 2026"]


def test_a_calculation_from_a_row_gets_no_false_warning() -> None:
    row = "2026-Q3,Harrow Lane,110,40,24"
    assert working_warnings("40 / 110 = 36.4 %", row) == []
    assert working_warnings("41 / 110 = 37.3 %", row) != []
    assert figure_warnings("Harrow Lane had 110 buses in Q3 2026.", [row]) == []
    assert figure_warnings("Harrow Lane had 101 buses in Q3 2026.", [row]) != []


def test_a_list_of_numbers_is_no_sum() -> None:
    assert working_warnings("mean(110,40,24) = 58", "110,40,24") == []
