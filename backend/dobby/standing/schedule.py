"""When standing work runs next. Pure functions; what they return is in UTC.

`cronsim` follows Debian's cron around clock changes: a run at a fixed time that the clock skips
happens right after the gap, and one at a time that comes twice happens once.
"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from itertools import islice, pairwise
from zoneinfo import ZoneInfo, available_timezones

from cronsim import CronSim, CronSimError

from dobby.contract import Trigger, TriggerKind
from dobby.core.errors import Invalid

_CLOSEST = timedelta(minutes=5)
_LOOK_AHEAD = 12  # occurrences checked for being too close together
_FIELDS = 5
_FARTHEST = timedelta(days=366 * 8)  # 29 February can be eight years away


def require_possible(trigger: Trigger, now: datetime) -> None:
    """Refuse a trigger that could never run, or would run all the time."""
    match trigger.kind:
        case TriggerKind.CRON:
            _require_schedule(trigger, now)
        case TriggerKind.ONCE:
            if trigger.at is None:
                raise Invalid("Choose the day and time at which it should run.")
            if trigger.at <= now:
                raise Invalid("That time has already passed. Choose a later one, or start it now.")
        case TriggerKind.PAGE_CHANGE if not trigger.url.startswith(("https://", "http://")):
            raise Invalid("Give the full address of the page to watch, starting with https://.")


def _require_schedule(trigger: Trigger, now: datetime) -> None:
    if trigger.timezone not in available_timezones():
        raise Invalid(f'"{trigger.timezone}" is not a time zone. Use a name such as Europe/London.')
    if len(trigger.cron.split()) != _FIELDS:
        raise Invalid(
            "A schedule has five parts: minute, hour, day of the month, month and day of the "
            'week. "0 9 * * 1-5" is nine o\'clock on weekdays.'
        )
    try:
        ahead = list(islice(_occurrences(trigger, now), _LOOK_AHEAD))
    except CronSimError as error:
        raise Invalid(f'"{trigger.cron}" is not a schedule: {error}.') from error
    if not ahead or ahead[0] - now > _FARTHEST:
        raise Invalid("This schedule never comes round. Check the day and the month.")
    if any(later - earlier < _CLOSEST for earlier, later in pairwise(ahead)):
        raise Invalid("Leave at least five minutes between two runs.")


def next_run(trigger: Trigger, after: datetime) -> datetime | None:
    """The first moment after `after`, or None when it waits for something else to happen."""
    match trigger.kind:
        case TriggerKind.CRON:
            return next(_occurrences(trigger, after), None)
        case TriggerKind.ONCE:
            return trigger.at if trigger.at is not None and trigger.at > after else None
        case TriggerKind.PAGE_CHANGE:
            return after + timedelta(minutes=trigger.every_minutes)
        case TriggerKind.WEBHOOK:
            return None


def _occurrences(trigger: Trigger, after: datetime) -> Iterator[datetime]:
    local = after.astimezone(ZoneInfo(trigger.timezone))
    return (moment.astimezone(UTC) for moment in CronSim(trigger.cron, local))
