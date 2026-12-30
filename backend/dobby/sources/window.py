"""Which dates of publication a job accepts."""

from dataclasses import dataclass
from datetime import datetime, time, timedelta

from dobby.contract import Limits


@dataclass(frozen=True)
class Window:
    after: datetime | None
    before: datetime | None

    @classmethod
    def of(cls, limits: Limits, now: datetime) -> Window:
        """Freshness counts back from the date the job is limited to, if there is one."""
        end = limits.as_of or now
        days = limits.freshness_days
        return cls(end - timedelta(days=days) if days else None, limits.as_of)

    @property
    def is_limited(self) -> bool:
        return self.after is not None or self.before is not None

    def is_later(self, published: datetime | None) -> bool:
        return bool(published and self.before and published > self.before)

    def is_too_old(self, published: datetime | None) -> bool:
        """A date without a time is stored as midnight, and stands for the whole day."""
        if published is None or self.after is None:
            return False
        has_time = published.time() != time()
        return (published if has_time else published + timedelta(days=1)) < self.after
