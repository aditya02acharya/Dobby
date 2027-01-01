"""Whether the words of a person carry a line of the brief that a model read out of them.

A model marks its own guesses as somebody's words when it is unsure or in a hurry. The words are
looked up, and whatever a line adds to them that can be checked makes the line a guess: a figure, a
date, a unit, a "not". So does a "not" that a line leaves out: "Use the web" is not what somebody
said who wrote "Do not use the web". Names are left out, because code cannot tell one from an
ordinary noun in every language. An invented name is the reviewer's to find.

"Nothing" is also an amount. "Cactus nothing" denies nothing in a line that asks how much.
"""

import re

from .figures import dates, figures, spelled_figures
from .guards import clause_before, negation
from .normalise import normalise

_ASKS_HOW_MUCH = re.compile(
    r"\b(?:how (?:much|many)|amounts?|quantit\w+|wie ?viele?|\w*mengen?|combien|hoeveel)\b",
    re.IGNORECASE,
)
_NOTHING = re.compile(
    r"\b(?:nothing|none|nichts|rien|niets)(?:(?=\s*(?:[.,;:!?)\n]|$))|(?P<whom>\s+(?:for|für|pour|voor)\b))",
    re.IGNORECASE,
)
_CLAUSES = re.compile(r"[.!?;:\n]|,\s")
# "About the cost say nothing" asks for silence, and is no amount.
_TELLS = re.compile(
    r"\b(?:say|tell|mention|state|name|show|list|write|include|add|report|reveal|disclose|about|"
    r"sag\w*|nenn\w*|erwähn\w*|schreib\w*|zeig\w*|verrat\w*|über|dis|dites|dire|mentionne\w*|"
    r"écri\w*|montre\w*|zeg|noem|vermeld|schrijf|toon|over)\b",
    re.IGNORECASE,
)


def carried_by(text: str, words: str, request: str) -> bool:
    """Whether `words` stand in `request`, and `text` says nothing checkable that they do not."""
    looked_up, written = normalise(words).text.strip(), normalise(request)
    if not looked_up:
        return False
    # Whole words, and with what stands before them: a "not" may have been left behind there.
    found = re.finditer(rf"(?<!\w){re.escape(looked_up)}(?!\w)", written.text)
    starts = [written.starts[each.start()] for each in found]
    # People write one wish on each line, often without a full stop.
    ahead = [clause_before(request, start).rpartition("\n")[2] for start in starts]
    clauses = [each + words for each in ahead]
    if _ASKS_HOW_MUCH.search(text):
        clauses += [_NOTHING.sub(_unless_an_amount, each) for each in clauses]
    if bool(negation(text)) not in {bool(negation(each)) for each in clauses}:
        return False
    given = [*figures(words), *spelled_figures(words)]
    # "One table" is a way of speaking. "Three pages" is a number somebody has to have said.
    counted = [each for each in spelled_figures(text) if max(each.values) > 1]
    said = dates(words)
    return all(
        any(each.agrees(other) and each.unit in ("", other.unit) for other in given)
        for each in [*figures(text), *counted]
    ) and all(any(each.agrees(other) for other in said) for each in dates(text))


def _unless_an_amount(nothing: re.Match[str]) -> str:
    """What remains of it: nothing in "cactus nothing" and "nothing for the cactus"."""
    before = _CLAUSES.split(nothing.string[: nothing.start()])
    of_what = next((each for each in reversed(before) if re.search(r"\w", each)), "")
    is_amount = (of_what or nothing["whom"]) and not _TELLS.search(of_what)
    return "" if is_amount else nothing.group()
