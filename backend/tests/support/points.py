"""An open point of a job, as triage or the agent would have recorded it."""

from datetime import datetime
from typing import Any

from dobby.contract import Effect
from dobby.store.tables import QuestionRow


def point(job_id: str, at: datetime, number: int = 1, **values: Any) -> QuestionRow:
    """One that was asked and about which there is nothing to assume, unless `values` say so."""
    usual: dict[str, Any] = {
        "job_id": job_id,
        "number": number,
        "text": "Which year?",
        "why": "The prices differ.",
        "changes": Effect.RESULT,
        "asked": True,
        "asked_at": at,
    }
    return QuestionRow(**usual | values)
