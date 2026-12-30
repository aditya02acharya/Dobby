import time
from random import Random

import pytest
from formulas import (
    Area,
    References,
    address,
    dependants,
    from_excel,
    split_address,
    to_excel,
)

SHEETS = ["Inputs", "My Mo'del"]


@pytest.mark.parametrize(
    ("libre", "excel"),
    [
        ("=SUM($Inputs.A1;B2:C3)", "=SUM(Inputs!A1,B2:C3)"),
        ("=$'My Mo''del'.$B$2*2", "='My Mo''del'!$B$2*2"),
        ("=SUM({1;2|3;4})", "=SUM({1,2;3,4})"),
        ('="a;b"&A1', '="a;b"&A1'),
        ("=LOG10(100)+Rate", "=LOG10(100)+Rate"),
        ("=SUM(A:A;1:3)", "=SUM(A:A,1:3)"),
    ],
)
def test_notations_translate_both_ways(libre: str, excel: str) -> None:
    assert to_excel(libre) == excel
    assert from_excel(excel) == libre


def test_ranges_over_several_sheets() -> None:
    assert to_excel("=SUM($Jan.A1:$Mar.A1)") == "=SUM(Jan:Mar!A1)"
    assert to_excel("=SUM($'Q 1'.A1:$Mar.B2)") == "=SUM('Q 1:Mar'!A1:B2)"
    references = References(["Jan", "Feb", "Mar"], {})
    assert references.of("=SUM($Jan.A1:$Mar.B2)", 0) == [Area(n, 0, 0, 1, 1) for n in range(3)]


def test_references() -> None:
    names = {"Rate": "$Inputs.$A$1", "Loop": "Loop+1", "Table1": Area(0, 1, 1, 2, 2)}
    references = References(SHEETS, names)

    def read(formula: str) -> list[Area]:
        return references.of(formula, home=1)

    assert read("=$Inputs.A1+B2") == [Area(0, 0, 0, 0, 0), Area(1, 1, 1, 1, 1)]
    assert read("=SUM($'My Mo''del'.C3:B2)") == [Area(1, 1, 1, 2, 2)]
    assert read('="B1"&LOG10(3)') == []
    assert read("=RATE*Table1[qty]") == [Area(0, 0, 0, 0, 0), Area(0, 1, 1, 2, 2)]
    assert read("=Loop") == []
    assert read("=SUM(A:A)") == [Area(1, 0, 0, 2**20 - 1, 0)]
    assert read("=$Elsewhere.A1") == []


def test_dependants_follow_chains_across_sheets() -> None:
    wide = Area(0, 0, 0, 5000, 0)
    reads = {
        (0, 0, 1): [Area(0, 0, 0, 0, 0)],
        (1, 0, 0): [Area(0, 0, 1, 0, 1)],
        (1, 5, 5): [wide],
        (1, 9, 9): [Area(1, 8, 8, 8, 8)],
        (0, 7, 7): [Area(0, 7, 7, 7, 7)],
    }
    assert dependants(reads, [(0, 0, 0)]) == {(0, 0, 1), (1, 0, 0), (1, 5, 5)}


def test_dependants_agree_with_a_plain_search() -> None:
    random = Random(7)

    def area() -> Area:
        top, left = random.randrange(40), random.randrange(12)
        bottom, right = top + random.choice((0, 0, 3, 30)), left + random.choice((0, 0, 5))
        return Area(random.randrange(2), top, left, bottom, right)

    for _ in range(50):
        reads = {(n % 2, n % 41, n % 13): [area(), area()] for n in range(30)}
        expected: set = set()
        reached = {(0, 5, 5), (1, 0, 0)}
        while reached - expected or not expected:
            seen = {
                reader
                for reader, areas in reads.items()
                for sheet, row, column in reached
                for a in areas
                if a.sheet == sheet and a.top <= row <= a.bottom and a.left <= column <= a.right
            }
            if seen <= expected:
                break
            expected |= seen
            reached |= seen
        assert dependants(reads, [(0, 5, 5), (1, 0, 0)]) == expected


def test_running_totals_are_traced_quickly() -> None:
    reads = {(0, row, 1): [Area(0, 0, 0, row, 0)] for row in range(20_000)}
    reads |= {(0, row, 2): [Area(0, row - 1, 1, row, 2)] for row in range(1, 20_000)}
    started = time.monotonic()
    assert len(dependants(reads, [(0, 0, 0)])) == 39_999
    assert time.monotonic() - started < 5


def test_addresses() -> None:
    assert address("Inputs", 0, 0) == "Inputs!A1"
    assert address("My Mo'del", 9, 27) == "'My Mo''del'!AB10"
    assert split_address("'My Mo''del'!$AB$10") == ("My Mo'del", 9, 27)
    assert split_address("A1") is None
    assert split_address("Inputs!A1:B2") is None
    assert split_address("Inputs!ZZZ1") is None
