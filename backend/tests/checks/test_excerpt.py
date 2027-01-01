"""What a model sees of a work that is too long to be sent whole."""

import pytest

from dobby.checks.excerpt import excerpt

ROWS = "\n".join(f"Costs!B{number}: {number * 7}" for number in range(1, 5_000))


@pytest.mark.parametrize(
    "text", [ROWS, "x" * 60_000, f"# One\n\n{'word ' * 9_000}\n\n# Two\n\nEnd."]
)
def test_a_work_without_short_paragraphs_is_not_left_out(text: str) -> None:
    seen = excerpt(text, [], 20_000)
    assert 10_000 < len(seen) <= 20_100


def test_the_place_of_a_finding_and_the_headings_come_first() -> None:
    text = f"# Costs\n\n{ROWS}\n\n# Dates\n\nThe hall opens in 2031."
    seen = excerpt(text, ["Costs!B4321"], 6_500)
    assert "Costs!B4321: 30247" in seen
    assert "# Dates\n\nThe hall opens in 2031." in seen
    assert "[…]" in seen


def test_a_short_work_is_sent_as_it_is() -> None:
    assert excerpt("One.\n\n\n Two.", [], 100) == "One.\n\n\n Two."
