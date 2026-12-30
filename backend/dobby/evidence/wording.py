"""How a deliverable words a claim, which is what the reviewers judge."""

from collections.abc import Sequence

from .marks import Statement
from .records import ClaimRecord

_LONGEST_WORDING = 1_000  # characters; a file without full stops is one long "sentence"


def as_written(claim: ClaimRecord, written: Sequence[Statement]) -> str:
    """Every wording the reader meets. A part of a sentence is shown with the rest of it."""
    wordings = dict.fromkeys(_wording(each) for each in written)
    if not wordings:  # only the start of a calculation, and in no deliverable itself
        return claim.row.text
    if len(wordings) == 1:
        return next(iter(wordings))
    return "\n".join(["The claim is made in several places:", *(f"- {each}" for each in wordings)])


def _wording(written: Statement) -> str:
    words, sentence = written.words, written.sentence
    if len(words) > _LONGEST_WORDING:
        return f"…{words[-_LONGEST_WORDING:]}"  # the end, which is next to the marker
    if words == sentence or len(sentence) > _LONGEST_WORDING:
        return words
    return sentence if len(sentence) < len(words) else f"{words} (part of: “{sentence}”)"
