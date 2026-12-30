"""What a person said after a line was agreed, for the reviewer who judges that line."""

from dobby.store.tables import ClauseRow


def requirement_words(clause: ClauseRow) -> str:
    """The line as the reviewer reads it."""
    later = "\n".join(f"“{each['words']}”" for each in clause.changed_by)
    if not later:
        return clause.text
    return f"{clause.text}\nThe person said later, and this counts more: {later}"
