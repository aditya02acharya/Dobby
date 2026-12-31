"""What a person said after a line was agreed, for the reviewer who judges that line."""

from dobby.contract import ClauseOrigin
from dobby.evidence.normalise import normalise
from dobby.store.tables import ClauseRow


def requirement_words(clause: ClauseRow) -> str:
    """The line as the reviewer reads it. The person's own words come with one that a model read
    from them later and that nobody has confirmed."""
    lines = [clause.text]
    is_reading = clause.origin == ClauseOrigin.ASSUMED and clause.command_id
    if is_reading and clause.words and not _same(clause.words, clause.text):
        lines.append(f"The person said “{clause.words}”, and this is how they were read.")
    if later := "\n".join(f"“{each['words']}”" for each in clause.changed_by):
        lines.append(f"The person said later, and this counts more: {later}")
    return "\n".join(lines)


def _same(one: str, other: str) -> bool:
    return normalise(one).text.strip(" .") == normalise(other).text.strip(" .")
