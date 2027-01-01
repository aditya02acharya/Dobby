"""What a person said or accepted after a line was agreed, for the reviewer who judges that line."""

from dobby.contract import ClauseOrigin
from dobby.evidence.normalise import normalise
from dobby.store.tables import CheckRow, ClauseRow

from .words import quoted

_LONGEST = 600  # characters of what was found before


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


def accepted_words(check: CheckRow | None) -> str:
    """Told to whoever judges a line again: no two reviewers use the same words, and nobody wants
    to be asked the same thing in others."""
    if check is None or check.accepted_in is None or not check.accepted_finding:
        return ""
    return (
        f"At the end of round {check.accepted_in} a reviewer found: "
        f"{quoted(check.accepted_finding, most=_LONGEST)} The person read that and accepted it, "
        "so that alone does not make it unmet. Anything else still does."
    )


def _same(one: str, other: str) -> bool:
    return normalise(one).text.strip(" .") == normalise(other).text.strip(" .")
