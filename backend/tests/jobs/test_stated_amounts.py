"""An amount that a model read out of a request has to be the one the words give."""

import time

import pytest

from dobby.jobs.stated_amounts import disagreement
from dobby.jobs.stated_limits import read_limits
from dobby.prompts.schemas import StatedLimit


@pytest.mark.parametrize(
    ("field", "value", "words"),
    [
        ("working_minutes", 120, "2 hours"),
        ("working_minutes", 30, "Take half an hour at most"),
        ("working_minutes", 90, "an hour and a half"),
        ("working_minutes", 90, "1 h 30 min"),
        ("working_minutes", 120, "höchstens 2 Stunden"),
        ("working_minutes", 120, "2時間以内"),
        ("freshness_days", 1826, "Not older than five years"),
        ("freshness_days", 7, "this week"),
        ("budget_usd", "5", "at most $5"),
        ("budget_usd", "1", "no more than a dollar"),
        ("budget_usd", "0.5", "50 cents"),
        ("as_of", "2023-12-31T23:59:59+01:00", "before 1 January 2024"),
        ("deadline_at", "2027-03-31T12:00:00+01:00", "by the end of Q1 2027"),
        ("deadline_at", "2027-01-01T12:00:00+01:00", "by Friday noon"),
        ("working_minutes", 90, "one and a half hours"),
        ("working_minutes", 90, "anderthalb Stunden"),
        ("working_minutes", 15, "a quarter of an hour"),
        ("working_minutes", 120, "a couple of hours"),
        ("freshness_days", 90, "the past quarter"),
        ("freshness_days", 14, "a fortnight"),
    ],
)
def test_what_the_words_say_is_kept(field, value, words) -> None:
    assert disagreement(field, value, words) == ""


@pytest.mark.parametrize(
    ("field", "value", "words", "why"),
    [
        ("working_minutes", 2, "2 hours", "do not say 2 minutes"),
        ("working_minutes", 30, "quickly", "do not say 30 minutes"),
        ("working_minutes", 30, "one and a half hours", "do not say 30 minutes"),
        ("freshness_days", 30, "the last 3 weeks", "do not say 30 days"),
        ("budget_usd", "5", "at most 5 euros", "counts in dollars"),
        ("budget_usd", "50", "at most $5", "do not say $50"),
        ("budget_usd", "1", "as cheaply as you can", "do not say $1"),
        ("deadline_at", "2027-03-31T12:00:00+01:00", "by 30 April", "do not say 31 March 2027"),
    ],
)
def test_another_number_unit_or_date_is_not(field, value, words, why) -> None:
    assert why in disagreement(field, value, words)


def test_a_limit_that_was_misread_is_refused_with_the_reason() -> None:
    limit = StatedLimit(field="working_minutes", value="2", words="take at most 2 hours")
    read = read_limits([limit], "Compare them, and take at most 2 hours.")
    assert not read.kept
    [(refused, why)] = read.refused
    assert (refused, why) == (limit, "The words do not say 2 minutes.")


def test_a_long_word_does_not_hold_everything_up() -> None:
    started = time.process_time()
    assert disagreement("working_minutes", 5, "a" * 60_000)
    assert time.process_time() - started < 1
