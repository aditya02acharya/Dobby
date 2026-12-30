"""The limits in force for a job, stated briefly."""

from datetime import UTC, datetime
from typing import Any

from dobby.contract import EffectiveLimits


def limits(*, as_of: str = "", **others: Any) -> EffectiveLimits:
    """`as_of` is a date such as 2026-11-30."""
    moment = datetime.fromisoformat(as_of).replace(tzinfo=UTC) if as_of else None
    return EffectiveLimits(as_of=moment, **others)
