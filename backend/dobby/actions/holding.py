"""When a proposal is put to a person.

One that sends a file of the job waits until the checks have looked at that file: nobody should be
asked to send something in which Dobby then finds a fault. The engine waits for the decision once
they have, so the state of the job says it, and nothing has to be stored about the proposal.
"""

from sqlalchemy import ColumnElement, func, or_

from dobby.contract import ActionStatus, JobStatus
from dobby.store.tables import ActionRow, JobRow

APPROVAL = "approval"  # `jobs.waiting_for` while the engine waits for a decision


def sends_a_file() -> ColumnElement[bool]:
    return func.cardinality(ActionRow.attachments) > 0


def is_put_to_a_person() -> ColumnElement[bool]:
    """Of an action together with its job. The desk, the cards and whatever else counts what waits
    for somebody go by this, or they would disagree."""
    is_asked_for = (JobRow.status == JobStatus.WAITING) & (JobRow.waiting_for == APPROVAL)
    return (ActionRow.status == ActionStatus.PROPOSED) & or_(~sends_a_file(), is_asked_for)
