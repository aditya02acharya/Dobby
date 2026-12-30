"""Deadlines and day limits on the days when the clocks change. A day then has 23 or 25 hours."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from dobby.contract import Limits
from dobby.engine import wording
from dobby.engine.forecast import in_words, next_day, time_left
from dobby.prompts.schemas import StatedLimit
from dobby.prompts.stated_limits import read_limits

BERLIN = ZoneInfo("Europe/Berlin")
LONG_BEFORE = datetime(2027, 1, 1, tzinfo=UTC)


def deadline(value: str) -> datetime:
    stated = [StatedLimit(field="deadline_at", value=value, words="by then")]
    read = read_limits(stated, "Do it by then.", BERLIN, now=LONG_BEFORE)
    return datetime.fromisoformat(read.values["deadline_at"])


@pytest.mark.parametrize(
    ("stated", "moment", "shown"),
    [
        # The end of a day is the end of that day there, whichever offset it then has.
        ("2027-03-28", "2027-03-28T21:59:59", "Sunday 28 March 2027, 23:59 (Europe/Berlin)"),
        ("2027-10-31", "2027-10-31T22:59:59", "Sunday 31 October 2027, 23:59 (Europe/Berlin)"),
        # 02:30 does not exist on that morning: it is read as half an hour after two, old time.
        ("2027-03-28T02:30", "2027-03-28T01:30:00", "Sunday 28 March 2027, 03:30 (Europe/Berlin)"),
        # 02:30 comes twice on that morning: the first one, which is the stricter reading.
        (
            "2027-10-31T02:30",
            "2027-10-31T00:30:00",
            "Sunday 31 October 2027, 02:30 (Europe/Berlin)",
        ),
    ],
)
def test_a_stated_deadline_is_a_real_moment_when_the_clocks_change(
    stated: str, moment: str, shown: str
) -> None:
    read = deadline(stated)
    assert read.astimezone(UTC) == datetime.fromisoformat(moment).replace(tzinfo=UTC)
    assert wording.moment(read, "Europe/Berlin") == shown


def test_the_time_left_on_a_short_day_is_what_really_remains() -> None:
    half_past_midnight = datetime(2027, 3, 27, 23, 30, tzinfo=UTC)  # 00:30 in Berlin, on the 28th
    left = time_left(Limits(deadline_at=deadline("2027-03-28")), 0, half_past_midnight)
    assert left.deadline == 22.5 * 3_600 - 1  # and not 23.5 hours, as the wall clocks suggest
    assert in_words(left.deadline or 0) == "22 hours"


def test_the_day_limit_starts_anew_at_midnight_there_on_a_short_day() -> None:
    half_past_one = datetime(2027, 3, 28, 0, 30, tzinfo=UTC)  # 01:30 in Berlin, before the change
    midnight = next_day(half_past_one, BERLIN)
    assert midnight.astimezone(UTC) == datetime(2027, 3, 28, 22, 0, tzinfo=UTC)
    assert (
        wording.moment(midnight, "Europe/Berlin") == "Monday 29 March 2027, 00:00 (Europe/Berlin)"
    )
