from decimal import Decimal

import pytest

from dobby.budget.prices import Prices, read_price
from dobby.gateway.types import Usage

PRICES = Prices(input=Decimal("0.000002"), output=Decimal("0.00001"), cached=Decimal("0.0000002"))


@pytest.mark.parametrize(
    "published", [None, "", "-1", -1, "NaN", "Infinity", "free", True, {}, 1e6]
)
def test_a_missing_or_strange_price_is_unknown_and_not_zero(published: object) -> None:
    assert read_price(published) is None


def test_a_published_price_of_zero_is_zero() -> None:
    assert read_price("0") == 0
    assert read_price("0.0000015") == Decimal("0.0000015")


def test_cached_input_is_charged_at_its_own_price() -> None:
    usage = Usage(input_tokens=1000, cached_tokens=900, output_tokens=10, reported=True)
    assert PRICES.cost(usage) == Decimal("0.0002") + Decimal("0.00018") + Decimal("0.0001")


def test_cached_input_without_a_price_of_its_own_is_charged_in_full() -> None:
    prices = Prices(input=Decimal("0.000002"), output=Decimal(0))
    assert prices.cost(Usage(input_tokens=1000, cached_tokens=900)) == Decimal("0.002")


def test_writing_to_a_cache_without_a_known_price_is_not_taken_for_cheap() -> None:
    prices = Prices(input=Decimal("0.000002"), output=Decimal(0))
    assert prices.cost(Usage(input_tokens=1000, cache_write_tokens=800)) == Decimal("0.0024")


def test_the_most_a_call_can_cost_includes_higher_prices_for_long_input() -> None:
    prices = Prices(
        input=Decimal("0.000001"),
        output=Decimal("0.000004"),
        request=Decimal("0.01"),
        tiers=[{"min_prompt_tokens": 1000, "prompt": "0.000002", "completion": "0.000008"}],
    )
    assert prices.most(100, 100) == Decimal("0.0105")
    assert prices.most(1000, 100) == Decimal("0.01") + Decimal("0.002") + Decimal("0.0008")


def test_long_input_is_charged_at_the_price_for_its_length() -> None:
    tiers = [
        {"min_prompt_tokens": 200, "prompt": "3", "completion": "5", "input_cache_read": "1"},
        {"min_prompt_tokens": 100, "prompt": "2", "completion": "4"},
    ]
    prices = Prices(input=Decimal(1), output=Decimal(2), tiers=tiers)
    assert prices.cost(Usage(input_tokens=99, output_tokens=1)) == 99 + 2
    assert prices.cost(Usage(input_tokens=100, cached_tokens=50, output_tokens=1)) == 200 + 4
    assert prices.cost(Usage(input_tokens=300, cached_tokens=100, output_tokens=1)) == 705


def test_the_length_from_which_on_a_model_costs_more() -> None:
    tiers = [
        {"min_prompt_tokens": 272_000, "prompt": "3"},
        {"min_prompt_tokens": 200_000, "prompt": "2"},
        {"min_prompt_tokens": 100_000, "prompt": "1", "completion": "4"},  # only the answers
    ]
    assert Prices(input=Decimal(1), output=Decimal(2), tiers=tiers).dearer_from == 200_000
    assert PRICES.dearer_from is None
