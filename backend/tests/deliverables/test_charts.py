"""Numbers in the data of a chart, as people and programs write them."""

import pytest

from dobby.core.errors import Invalid
from dobby.deliverables.charts import parse_chart


def drawn(cell: str) -> float | None:
    chart = parse_chart(f'title: Result\nYear, Profit\n2025, 7\n2026, "{cell}"')
    return chart.series[0].values[1]


@pytest.mark.parametrize(
    ("cell", "value"),
    [
        ("(5)", -5), ("($1,234.50)", -1234.5), ("$(5)", -5), ("(5)%", -5), ("(EUR 5)", -5),
        ("(-5)", -5), ("-5", -5), ("−5", -5), ("–5", -5), ("—5", -5), ("-$5", -5),
        ("$-5", -5), ("-EUR 5", -5), ("- 5", -5), ("-1 234 567", -1_234_567),
        ("5", 5), ("+5", 5), ("$5", 5), ("5 %", 5), ("12 (est.)", 12), ("about 5", 5),
        ("12,345", 12_345), ("1,00,000", 100_000), ("1'000", 1000), ("", None), ("–", None),
    ],
)  # fmt: skip
def test_what_is_below_zero_is_drawn_below_zero(cell: str, value: float | None) -> None:
    assert drawn(cell) == value


@pytest.mark.parametrize(
    "cell",
    [
        "5-10", "1–3", "5-", "(5", "growth (5)", "1,5", "1 234,5", "0,125", "1.234.567",
        "2026-12-30", "1.5e6", "2E-3", "3/4", "10:30",
    ],
)  # fmt: skip
def test_what_could_be_two_numbers_is_refused(cell: str) -> None:
    with pytest.raises(Invalid, match="line 2 of the chart data cannot be read"):
        drawn(cell)
