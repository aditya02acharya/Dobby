from datetime import UTC, datetime, timedelta

import pytest

from dobby.contract import Trigger, TriggerKind
from dobby.core.errors import Invalid
from dobby.standing.schedule import next_run, require_possible

NOW = datetime(2026, 12, 30, 9, 0, tzinfo=UTC)


def cron(expression: str, timezone: str = "UTC") -> Trigger:
    return Trigger(kind=TriggerKind.CRON, cron=expression, timezone=timezone)


def runs(trigger: Trigger, after: datetime, count: int) -> list[str]:
    found = []
    for _ in range(count):
        moment = next_run(trigger, after)
        assert moment is not None
        assert moment.utcoffset() == timedelta(0)
        found.append(f"{moment:%m-%d %H:%M}")
        after = moment
    return found


def test_a_schedule_follows_the_wall_clock_of_its_own_place():
    nine = cron("0 9 * * *", "Europe/Berlin")
    before_spring = datetime(2027, 3, 27, 0, 0, tzinfo=UTC)
    assert runs(nine, before_spring, 3) == ["03-27 08:00", "03-28 07:00", "03-29 07:00"]


def test_a_time_that_the_clock_skips_runs_once_right_after():
    half_past_two = cron("30 2 * * *", "Europe/Berlin")  # does not exist on 28 March
    assert runs(half_past_two, datetime(2027, 3, 27, 12, 0, tzinfo=UTC), 2) == [
        "03-28 01:00",
        "03-29 00:30",
    ]


def test_a_time_that_comes_twice_runs_once():
    half_past_two = cron("30 2 * * *", "Europe/Berlin")  # comes twice on 31 October
    found = runs(half_past_two, datetime(2027, 10, 30, 12, 0, tzinfo=UTC), 2)
    assert len({day.split()[0] for day in found}) == 2


def test_a_page_is_looked_at_after_its_interval_and_a_webhook_never_by_time():
    page = Trigger(kind=TriggerKind.PAGE_CHANGE, url="https://example.com", every_minutes=30)
    assert next_run(page, NOW) == NOW + timedelta(minutes=30)
    assert next_run(Trigger(kind=TriggerKind.WEBHOOK), NOW) is None


def test_once_is_only_ahead_until_it_has_passed():
    once = Trigger(kind=TriggerKind.ONCE, at=NOW + timedelta(hours=1))
    assert next_run(once, NOW) == once.at
    assert next_run(once, NOW + timedelta(hours=1)) is None


@pytest.mark.parametrize(
    ("trigger", "problem"),
    [
        (cron("0 9 * *"), "five parts"),
        (cron("0 0 9 * * 1"), "five parts"),
        (cron("0 25 * * *"), "is not a schedule"),
        (cron("0 9 30 2 *"), "never comes round|is not a schedule"),
        (cron("* * * * *"), "five minutes"),
        (cron("0,2 9 * * *"), "five minutes"),
        (cron("0 9 * * *", "Mars/Olympus"), "not a time zone"),
        (Trigger(kind=TriggerKind.ONCE), "Choose the day"),
        (Trigger(kind=TriggerKind.ONCE, at=NOW), "already passed"),
        (Trigger(kind=TriggerKind.PAGE_CHANGE, url="example.com"), "https://"),
    ],
)
def test_a_trigger_that_cannot_work_is_refused(trigger, problem):
    with pytest.raises(Invalid, match=problem):
        require_possible(trigger, NOW)


@pytest.mark.parametrize("expression", ["*/5 * * * *", "0 9 * * 1-5", "0 0 29 2 *"])
def test_ordinary_schedules_are_accepted(expression):
    require_possible(cron(expression), NOW)
