"""Code decides what comes first, so the same choice comes out the same however it is put."""

from itertools import permutations

import pytest

from dobby.choices.matter import Matter, shown
from dobby.choices.swaying import Swaying
from dobby.choices.weighing import Weighed, order
from dobby.choices.wording import because, result, would_change
from dobby.contract import Importance
from tests.support.choosing import BALCONY, PRICE, SUPPLIERS, WAIT, criterion, matter


def winner(given: Matter) -> str | None:
    found = Weighed(given).winner
    return found.name if found else None


def close(given: Matter) -> bool:
    return Swaying(Weighed(given)).is_close


def test_a_much_shorter_wait_beats_a_slightly_lower_price():
    assert winner(SUPPLIERS) == "Brandt"
    assert [each.name for each in order(Weighed(SUPPLIERS))] == ["Brandt", "Kranz", "Vogel"]


@pytest.mark.parametrize("shuffled", list(permutations(SUPPLIERS.options)))
def test_the_order_of_the_options_changes_nothing(shuffled):
    assert winner(SUPPLIERS.model_copy(update={"options": shuffled})) == "Brandt"


def test_other_names_units_and_order_of_the_criteria_change_nothing():
    cents = matter(
        [
            criterion("how long we wait", unit="days", said="x"),
            criterion("cost", importance="much", unit="cents", said="x"),
        ],
        {"Brandt": (56, 4_800_000), "Kranz": (98, 4_400_000), "Vogel": (63, 5_600_000)},
    )
    assert winner(cents) == winner(SUPPLIERS)
    assert close(cents) == close(SUPPLIERS)


@pytest.mark.parametrize("values", [(900_000, 90), (90_000, 6), (50_000, 9), (47_000, 200)])
def test_an_option_that_nobody_would_take_does_not_change_the_winner(values):
    more = matter([PRICE, WAIT], {"Brandt": (48_000, 8), "Kranz": (44_000, 14), "Odd": values})
    assert winner(more) == "Brandt"


def test_the_person_can_turn_the_result_round():
    assert winner(SUPPLIERS.with_importance("delivery time", Importance.NONE)) == "Kranz"


def test_a_limit_takes_an_option_out_however_good_the_rest_is():
    under = PRICE.model_copy(update={"limit": 46_000, "limit_said": "at most 46,000"})
    limited = matter([under, WAIT], {"Brandt": (48_000, 1), "Kranz": (44_000, 14)})
    assert winner(limited) == "Kranz"
    assert because(Weighed(limited)) == "All the others break a limit."


def test_an_unknown_value_is_never_filled_and_makes_the_result_close():
    unknown = matter([PRICE, WAIT], {"Brandt": (48_000, 8), "Kranz": (47_000, None)})
    weighed = Weighed(unknown)
    lead = weighed.lead(unknown.options[1], unknown.options[0])
    assert lead.least < 0 < lead.likely < lead.most
    assert close(unknown)
    assert would_change(weighed, Swaying(weighed)) == (
        "The delivery time of Kranz is not known, which could put Brandt first."
    )


def test_an_unknown_value_that_can_change_nothing_does_not_make_it_close():
    small = criterion("colour", "high", "little", "of 10", said="x")
    clear = matter([PRICE, small], {"Brandt": (20_000, 5), "Kranz": (48_000, None)})
    assert winner(clear) == "Brandt"
    assert not close(clear)


def test_whether_it_keeps_to_a_limit_is_not_assumed():
    must = BALCONY.model_copy(update={"limit": 1, "limit_said": "with a balcony"})
    flats = matter([PRICE, must], {"Harbour": (1_100, None), "Mill": (1_500, 1)})
    weighed = Weighed(flats)
    assert winner(flats) == "Harbour"
    assert close(flats)
    assert "not certain that Harbour keeps to your limit" in would_change(weighed, Swaying(weighed))


def test_ranges_that_overlap_are_close_and_ranges_that_do_not_are_firm():
    only_price = PRICE
    apart = matter([only_price], {"A": ((40, 44),), "B": ((60, 70),)})
    overlapping = matter([only_price], {"A": ((40, 65),), "B": ((60, 70),)})
    assert (winner(apart), close(apart)) == ("A", False)
    assert (winner(overlapping), close(overlapping)) == ("A", True)


def test_a_value_that_is_a_little_off_makes_it_close():
    near = matter([PRICE], {"A": (100,), "B": (103,)})
    far = matter([PRICE], {"A": (100,), "B": (140,)})
    assert close(near)
    assert not close(far)
    weighed = Weighed(near)
    said = would_change(weighed, Swaying(weighed))
    assert said == "If the price of B fell below about 100 €, A would no longer come first."


def test_what_the_person_can_settle_at_once_is_said_before_an_open_value():
    warranty = criterion("warranty", better="high", unit="years")
    rows = {"Brandt": (48_000, 8, 5), "Kranz": (40_000, 14, 5), "Vogel": (56_000, 9, None)}
    assumed = criterion("delivery", unit="weeks")
    weighed = Weighed(matter([PRICE, assumed, warranty], rows))
    said = would_change(weighed, Swaying(weighed))
    assert said == "If delivery counted a little, Kranz would come first."


def test_only_an_assumed_importance_makes_it_close():
    """What somebody said counts as they said it. What nobody said may be one step off."""
    rows = {"Brandt": (48_000, 9), "Kranz": (38_000, 14)}
    said = matter([PRICE, WAIT.model_copy(update={"importance": Importance.MUCH})], rows)
    assumed = matter([PRICE, criterion("delivery time", importance="much", unit="weeks")], rows)
    shift = Swaying(Weighed(assumed)).guessed
    assert Swaying(Weighed(said)).guessed is None
    assert shift is not None
    assert shift.winner is not None
    assert (shift.criterion.name, shift.to, shift.winner.name) == (
        "delivery time",
        Importance.SOME,
        "Kranz",
    )
    assert close(assumed)


def test_two_that_come_out_level_have_no_winner():
    level = matter([PRICE, WAIT], {"A": (100, 5), "B": (100, 5)})
    weighed = Weighed(level)
    assert weighed.winner is None
    assert result(weighed, Swaying(weighed)) == "Nothing comes first: A and B come out level."


def test_what_nobody_knows_is_not_called_level():
    open_ = matter([PRICE], {"A": (100,), "B": (None,)})
    weighed = Weighed(open_)
    assert result(weighed, Swaying(weighed)) == (
        "Nothing comes first: too little is known to tell A and B apart."
    )
    assert because(weighed) == ""
    assert would_change(weighed, Swaying(weighed)) == "The price of B is not known."


def test_a_threshold_stays_on_its_side_of_the_value():
    near = matter([PRICE], {"A": (1157,), "B": (1159,)})
    weighed = Weighed(near)
    assert would_change(weighed, Swaying(weighed)) == (
        "If the price of B fell below about 1,157 €, A would no longer come first."
    )


def test_an_option_that_is_worse_in_everything_is_named():
    weighed = Weighed(SUPPLIERS)
    assert weighed.beaten_by(SUPPLIERS.options[2]) == SUPPLIERS.options[0]
    assert weighed.beaten_by(SUPPLIERS.options[1]) is None


def test_better_in_what_does_not_count_is_better_somewhere():
    """The person sees that the wait is shorter there, whatever counts for them."""
    given = matter([PRICE, WAIT], {"Brandt": (48_000, 8), "Kranz": (44_000, 14)})
    weighed = Weighed(given.with_importance("delivery time", Importance.NONE))
    assert winner(weighed.matter) == "Kranz"
    assert weighed.beaten_by(given.options[0]) is None


def test_people_are_not_ranked():
    of_people = SUPPLIERS.model_copy(update={"of_people": True})
    weighed = Weighed(of_people)
    assert order(weighed) == of_people.options
    assert "for a person to decide" in result(weighed, Swaying(weighed))
    assert because(weighed) == would_change(weighed, Swaying(weighed)) == ""


def test_the_sentences_give_the_values_that_decide():
    weighed = Weighed(SUPPLIERS)
    assert result(weighed, Swaying(weighed)) == "Brandt comes first."
    assert because(weighed) == (
        "It is ahead of Kranz on delivery time (8 weeks against 14 weeks). Price counts more, but "
        "Kranz is ahead there by less (44,000 € against 48,000 €)."
    )
    assert would_change(weighed, Swaying(weighed)) == (
        "If the price of Kranz fell below about 37,700 €, Brandt would no longer come first."
    )


def test_only_what_counts_as_much_is_said_to_weigh_less():
    given = matter([PRICE, WAIT], {"Brandt": (48_000, 8), "Kranz": (44_000, 14)})
    weighed = Weighed(given.with_importance("delivery time", PRICE.importance))
    assert because(weighed) == (
        "It is ahead of Kranz on delivery time (8 weeks against 14 weeks). Here that weighs more "
        "than price (44,000 € against 48,000 €), where Kranz is ahead."
    )


@pytest.mark.parametrize(
    ("value", "unit", "words"),
    [
        (48_000, "€", "48,000 €"),
        (1, "weeks", "1 week"),
        (2.5, "weeks", "2.5 weeks"),
        (0, "yes or no", "No"),
        (12.0, "%", "12%"),
        (0.1, "", "0.1"),
    ],
)
def test_values_read_as_a_person_writes_them(value, unit, words):
    assert shown(value, unit) == words


def test_people_are_set_out_with_a_year_as_a_limit():
    since = criterion("licence since", better="low", unit="")
    since = since.model_copy(update={"limit": 2020, "limit_said": "since 2020 at the latest"})
    given = matter([since], {"Brandt": (2019,), "Kranz": (2021,)})
    given = given.model_copy(update={"of_people": True})
    assert given.limits_in_words() == ["at most 2020"]
    assert [given.in_words(each) for each in given.options] == [["2019"], ["2021"]]
