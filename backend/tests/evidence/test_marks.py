"""Which words a claim stands behind, and which words no claim does."""

import time

import pytest

from dobby.evidence.marks import claim_marks, markers, report, statements

TEXT = """# Buses

The city has 120 electric buses[^c1], but only 104 are in service[^c2]. \
Harrow Lane has no chargers. The rest costs 49.4 million euros.

| Depot | Parked |
|---|---|
| Harrow Lane | 16[^c3] |

```python
answer = "[^c9]"
```
"""


def _utf16(text: str, start: int, end: int) -> str:
    return text.encode("utf-16-le")[start * 2 : end * 2].decode("utf-16-le")


def test_a_mark_covers_the_words_up_to_its_marker() -> None:
    marks = claim_marks(TEXT)

    assert [_utf16(TEXT, mark.start, mark.end) for mark in marks] == [
        "The city has 120 electric buses",
        "only 104 are in service",
        "16",
    ]
    assert _utf16(TEXT, marks[0].end, marks[0].marker_end) == "[^c1]"


def test_offsets_count_as_a_browser_counts() -> None:
    text = "😀 The city has 120 buses.[^c1]"

    [mark] = claim_marks(text)

    assert _utf16(text, mark.start, mark.end).endswith("The city has 120 buses.")
    assert mark.marker_end == len(text) + 1  # the emoji is two units


def test_markers_in_code_are_not_citations() -> None:
    assert markers(TEXT) == [1, 2, 3]


def test_words_to_send_are_read_as_words() -> None:
    text = "```copy\nDear Ines,\n\nit costs £5.[^c1] It was £4 in 2024.\n```"

    found = report(text, {1}, [])

    assert [text[each.start : each.end] for each in found.marks] == ["it costs £5."]
    assert [each.text for each in found.uncited] == ["It was £4 in 2024."]


def test_report_names_orphans_and_uncited_statements() -> None:
    found = report(TEXT, {1, 2}, [])

    assert found.orphans == [3]
    assert [(each.text, each.why) for each in found.uncited] == [
        ("The rest costs 49.4 million euros.", "figure")
    ]


def test_a_sentence_may_end_in_a_number() -> None:
    text = (
        "It opened on 3 May 2026. Buses cost 5 million. Am 3. Mai fuhren 7 Busse. See no. 5 there."
    )

    assert [each.text for each in report(text, set(), []).uncited] == [
        "It opened on 3 May 2026.",
        "Buses cost 5 million.",
        "Am 3. Mai fuhren 7 Busse.",
        "See no. 5 there.",
    ]


def test_a_workbook_cell_is_read_with_its_row() -> None:
    text = (
        "Costs!A1: Depot\nCosts!B1: Buses\nCosts!A2: Harrow Lane\nCosts!B2: 104[^c1]\nCosts!B3: 7"
    )

    [statement] = statements(text)

    assert statement.words == "104"
    assert statement.sentence == "Depot: Harrow Lane; Buses: 104"
    assert [each.text for each in report(text, {1}, []).uncited] == ["7"]


@pytest.mark.parametrize(
    "table",
    [
        "| | Buy | Rent |\n|---|---|---|\n| Size | 18 m²[^c1] | 14 m²[^c2] |",
        "|| Buy | Rent |\n|---|---|---|\n| Size | 18 m²[^c1] | 14 m²[^c2] |",
    ],
)
def test_an_empty_corner_does_not_move_the_headings(table: str) -> None:
    """ "Rent: 18 m²" would be judged against the offer to buy, and fail."""
    first = statements(table)[0]
    assert first.sentence == "Size; Buy: 18 m²; Rent: 14 m²"


def test_a_long_table_takes_no_longer_than_its_length() -> None:
    rows = "".join(f"| Depot {n} | {n}[^c1] |\n" for n in range(10_000))

    started = time.monotonic()
    found = statements(f"| Depot | Buses |\n|---|---|\n{rows}")

    assert len(found) == 10_000
    assert time.monotonic() - started < 20  # it took minutes when each cell read the whole table
