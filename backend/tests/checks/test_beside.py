"""A shared value that is somewhere in a file, while its name has another one beside it."""

import pytest

from dobby.checks.kinds.beside import other_value


@pytest.mark.parametrize(
    ("text", "workbook"),
    [
        ("The budget is €520.\n\nEvery bus costs €512.", False),
        ("The budget comes to 520.\n\nEvery bus costs €512.", False),
        ("| Item | Euros |\n|---|---|\n| Budget | 520 |\n| Rent | 512 |", False),
        ("Costs!A1: Budget\nCosts!B1: 520\nCosts!A2: Rent\nCosts!B2: 512", True),
    ],
)
def test_the_name_has_another_value(text: str, workbook: bool) -> None:
    assert other_value(text, "budget", "512", "€", workbook=workbook).strip("€") == "520"


@pytest.mark.parametrize(
    "text",
    [
        "The budget is €512.\n\nLast year the budget was €520.",
        "The old budget was €520. Now it is €512.",
        "## Budget\n\nWe need €512.\n\n## Before\n\nThe budget was €520.",
        "The budget has 4 parts.\n\nWe need €512.",
        "The budget is 3 weeks late.\n\nWe need €512.",
        "We need €512.",
        "| Item | 2025 | 2026 |\n|---|---|---|\n| Budget | 480 | 520 |\n\nWe need €512.",
        "| Item | Euros |\n|---|---|\n| Budget 2025 | 520 |\n\nWe need €512.",
        "| Item | 2025 |\n|---|---|\n| Budget | €520 |\n\nWe need €512.",
        "| Budget | 4 parts |\n\nWe need €512.",
        "The 2025 budget was €480.\n\nFor 2026 we need €512.",
        "## Results of 2025\n\nThe budget was €480.\n\n## Now\n\nWe need €512.",
        "The budget is €20 above last year's.\n\nWe need €512.",
        "The budget is 3 times that of Leeds.\n\nWe need €512.",
        "See Budget 2 for the parts.\n\nWe need €512.",
    ],
)
def test_nothing_tells_that_it_is_wrong(text: str) -> None:
    assert other_value(text, "Budget", "512", "€") == ""


def test_a_column_of_a_workbook_for_another_year() -> None:
    text = "Costs!A1: Item\nCosts!B1: 2025\nCosts!A2: Budget\nCosts!B2: 520\nTotal!A1: 512"
    assert other_value(text, "Budget", "512", "€", workbook=True) == ""
