"""A mark on a page stands where its value does, or there is none."""

import pytest

from dobby.choices.matter import YES_OR_NO, Matter
from dobby.choices.view import as_contract
from dobby.contract import Choice
from dobby.store.tables import ChoiceRow
from tests.support.choosing import criterion, matter
from tests.support.rows import MOMENT


def seen(given: Matter) -> Choice:
    stored = given.model_dump(mode="json")
    row = ChoiceRow(
        id="cho_1", job_id="job_1", number=1, claim_number=1, matter=stored, changed_at=MOMENT
    )
    return as_contract(row)


def places(choice: Choice) -> dict[str, list[float]]:
    return {each.name: each.values[0].at for each in choice.options}


def test_every_option_has_its_place_between_the_least_and_the_most():
    rent = criterion("rent", unit="€", limit=1_300)
    choice = seen(matter([rent], {"Elm": (980,), "Harbour": (1_160,), "Mill": (1_420,)}))
    assert places(choice) == {"Elm": [0.0], "Harbour": [0.4091], "Mill": [1.0]}
    assert (choice.criteria[0].limit_at, choice.criteria[0].less_is_better) == (0.7273, True)


def test_a_range_has_two_ends_and_what_nobody_knows_has_no_place():
    way = criterion("way", unit="minutes")
    choice = seen(matter([way], {"A": ((20, 25),), "B": (10,), "C": (40,), "D": (None,)}))
    assert places(choice) == {"A": [0.3333, 0.5], "B": [0.0], "C": [1.0], "D": []}
    assert choice.criteria[0].limit_at is None


def test_a_limit_that_all_keep_to_lies_beyond_them():
    warranty = criterion("warranty", "high", unit="years", limit=2)
    choice = seen(matter([warranty], {"A": (4,), "B": (6,)}))
    assert places(choice) == {"A": [0.5], "B": [1.0]}
    assert (choice.criteria[0].limit_at, choice.criteria[0].less_is_better) == (0.0, False)


@pytest.mark.parametrize(
    ("unit", "values", "less"),
    [
        ("€", (100, 100), True),  # all alike
        ("€", (100, None), True),
        ("€", (None, None), None),
        (YES_OR_NO, (1, 0), None),
        ("", (1995, 2020), None),  # years
    ],
)
def test_where_a_place_would_say_nothing_there_is_none(unit, values, less):
    first, second = values
    choice = seen(matter([criterion("it", unit=unit)], {"A": (first,), "B": (second,)}))
    assert places(choice) == {"A": [], "B": []}
    assert choice.criteria[0].less_is_better is less


def test_people_are_not_held_against_one_another():
    pay = criterion("pay", unit="€", limit=50_000)
    given = matter([pay], {"Ann": (40_000,), "Bo": (55_000,)}, of_people=True)
    choice = seen(given)
    assert places(choice) == {"Ann": [], "Bo": []}
    assert (choice.criteria[0].limit_at, choice.criteria[0].less_is_better) == (None, None)
