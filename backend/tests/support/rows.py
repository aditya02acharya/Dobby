"""Rows with sensible values, for tests that need one to exist."""

from datetime import UTC, datetime
from typing import Any

from dobby.store.tables import JobRow

MOMENT = datetime(2026, 12, 30, 9, 0, tzinfo=UTC)


def job_row(**changes: Any) -> JobRow:
    values: dict[str, Any] = {
        "title": "Compare two suppliers",
        "request": "Compare the two suppliers in the attached offers.",
        "model": "gateway/model",
        "limits": {},
        "requested_by": "Owner",
        "created_at": MOMENT,
        "updated_at": MOMENT,
    }
    return JobRow(**values | changes)
