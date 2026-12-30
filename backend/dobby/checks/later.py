"""What a person said after a line was agreed, for the reviewer who judges that line."""

from dobby.store.tables import ClauseRow

from .records import JobRecords


def requirement_words(clause: ClauseRow, records: JobRecords) -> str:  # noqa: ARG001 - R2b reads them
    """The line as the reviewer reads it."""
    return clause.text
