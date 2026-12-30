"""A value that several files share, written differently in each of them."""

import pytest

from dobby.checks.kinds.stating import states


@pytest.mark.parametrize(
    ("text", "value", "unit"),
    [
        ("Costs!B4: 0.125", "12.5%", ""),
        ("Costs!B4: 0.12496", "12.5", "%"),
        ("Costs!B4: 412.3456", "412.35", "EUR"),
        ("Costs!B4: 412345.67", "412,346", ""),
        ("Costs!B4: 412000", "€412,000", ""),
        ("Plan!A2: 2027-05-03", "3 May 2027", ""),
        ("Plan!A2: Harrow Lane", "Harrow Lane", ""),
    ],
)
def test_a_workbook_that_agrees_with_the_report(text: str, value: str, unit: str) -> None:
    assert states(text, value, unit, workbook=True)


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("We need €412 thousand.", "412,345"),
        ("It starts on 3 May 2027.", "2027-05-03"),
        ("It starts in Q3 2027.", "Q3 2027"),
        ("It starts on 4 May.", "4 May 2027"),
    ],
)
def test_a_text_that_agrees(text: str, value: str) -> None:
    assert states(text, value)


@pytest.mark.parametrize(
    ("text", "value", "workbook"),
    [
        ("There are 118 buses.", "120", False),
        ("There are 100 buses.", "104", False),
        ("There are 104 buses.", "104.4", False),
        ("We need €412 thousand.", "421,345", False),
        ("The share is 0.125.", "12.5%", False),  # only a workbook stores it that way
        ("Costs!B4: 0.131", "12.5%", True),
        ("Costs!B4: 12.6", "12.5%", True),
        ("It starts on 4 May 2027.", "2027-05-03", False),
        ("It starts in May 2027.", "4 May 2027", False),
    ],
)
def test_values_that_differ(text: str, value: str, workbook: bool) -> None:
    assert not states(text, value, workbook=workbook)
