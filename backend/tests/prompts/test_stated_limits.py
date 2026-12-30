from datetime import datetime, timedelta, timezone

import pytest

from dobby.contract import Limits
from dobby.prompts.schemas import StatedLimit
from dobby.prompts.stated_limits import read_limits

REQUEST = (
    "Compare the offers by Friday noon. Don't spend more than $2, and use only the attached files. "
    "Do not send or publish anything. Only marenholt.example please."
)
SITE = "marenholt.example"
BERLIN = timezone(timedelta(hours=1))


@pytest.mark.parametrize(
    ("field", "value", "words", "expected"),
    [
        ("budget_usd", "$2.00", "spend more than $2", "2.00"),
        ("source_mode", "supplied_only", "only the attached files", "supplied_only"),
        ("allowed_domains", "https://Marenholt.example/", "Only marenholt.example", [SITE]),
        ("deadline_at", "2027-01-01T12:00", "by Friday noon", "2027-01-01T12:00:00+01:00"),
        ("as_of", "2027-01-01", "by Friday noon", "2027-01-01T23:59:59+01:00"),
    ],
)
def test_a_limit_the_person_wrote_is_read(field, value, words, expected):
    found = read_limits([StatedLimit(field=field, value=value, words=words)], REQUEST, BERLIN)
    assert found.values == {field: expected}
    assert not found.refused
    Limits.model_validate(found.values)


@pytest.mark.parametrize(
    ("field", "value", "words"),
    [
        ("budget_usd", "5", "at most $5"),  # nobody wrote that
        ("budget_usd", "5", ""),
        ("budget_usd", "little", "spend more than $2"),
        ("budget_usd", "-1", ""),
        ("working_minutes", "0", "by Friday noon"),
        ("source_mode", "none", "only the attached files"),
        ("forbid", "inspect", "Do not send"),
        ("deadline_at", "Friday", "by Friday noon"),
        ("allowed_domains", "the town", "Only marenholt.example"),
        ("blocked_domains", "marenholt.example, gov", "Only marenholt.example"),
        # Read carelessly, these would be 2 minutes, 2 days, 2 dollars, and 550 dollars.
        ("working_minutes", "2 hours", "by Friday noon"),
        ("freshness_days", "2 weeks", "by Friday noon"),
        ("budget_usd", "2k", "spend more than $2"),
        ("budget_usd", "5,50", "spend more than $2"),
        ("budget_usd", "-2", "spend more than $2"),
        # Parts of words are not what the person wrote.
        ("budget_usd", "2", "spend more tha"),
    ],
)
def test_a_limit_that_was_not_stated_or_makes_no_sense_is_refused(field, value, words):
    found = read_limits([StatedLimit(field=field, value=value, words=words)], REQUEST)
    assert found.values == {}
    [(limit, reason)] = found.refused
    assert limit.field == field
    assert reason


def test_part_of_a_number_is_not_what_the_person_wrote():
    stated = [StatedLimit(field="budget_usd", value="5", words="under $5")]
    assert read_limits(stated, "Find a chair under $50.").values == {}
    assert read_limits(stated, "Do it under $5.").values == {"budget_usd": "5"}


def test_only_the_host_of_an_address_is_kept():
    value = "https://www.münchen.example/a/report.pdf, *.b.example"
    stated = [StatedLimit(field="allowed_domains", value=value, words="Only")]
    hosts = read_limits(stated, "Only these.").values["allowed_domains"]
    assert hosts == ["xn--mnchen-3ya.example", "b.example"]


def test_a_deadline_in_the_past_is_not_believed():
    """A model that takes the wrong year would end the job before it began."""
    now = datetime(2026, 12, 30, 10, tzinfo=BERLIN)
    for value, kept in (("2026-01-01", False), ("2027-01-01", True)):
        stated = [StatedLimit(field="deadline_at", value=value, words="by Friday noon")]
        found = read_limits(stated, REQUEST, BERLIN, now=now)
        assert bool(found.kept) == kept
        assert bool(found.refused) != kept


def test_what_the_person_forbids_becomes_a_permission():
    words = "Do not send or publish anything"
    found = read_limits([StatedLimit(field="forbid", value="share, publish", words=words)], REQUEST)
    assert found.values == {"permissions": {"publish": "deny", "share": "deny"}}
    Limits.model_validate(found.values)
