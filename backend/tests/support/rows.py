"""Rows with sensible values, for tests that need one to exist."""

from datetime import UTC, datetime
from typing import Any

from dobby.store.tables import JobFileRow, JobRow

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


def job_file(job_id: str, file_id: str, path: str = "", letter: str = "A") -> JobFileRow:
    """`path` matters to tests in which somebody reads the file by its name."""
    return JobFileRow(
        job_id=job_id, file_id=file_id, letter=letter, path=path or file_id, added_at=MOMENT
    )
