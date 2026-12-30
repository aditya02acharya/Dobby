"""Whether the words of a person carry a line of the brief that a model read out of them.

A model marks its own guesses as somebody's words when it is unsure or in a hurry. The words are
looked up, and whatever a line adds to them that can be checked makes the line a guess: a figure, a
date, a unit, a "not". So does a "not" that a line leaves out: "Use the web" is not what somebody
said who wrote "Do not use the web". Names are left out, because code cannot tell one from an
ordinary noun in every language. An invented name is the reviewer's to find.
"""

import re

from .figures import dates, figures, spelled_figures
from .guards import clause_before, negation
from .normalise import normalise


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
    if bool(negation(text)) not in {bool(negation(each + words)) for each in ahead}:
        return False
    given = [*figures(words), *spelled_figures(words)]
    # "One table" is a way of speaking. "Three pages" is a number somebody has to have said.
    counted = [each for each in spelled_figures(text) if max(each.values) > 1]
    said = dates(words)
    return all(
        any(each.agrees(other) and each.unit in ("", other.unit) for other in given)
        for each in [*figures(text), *counted]
    ) and all(any(each.agrees(other) for other in said) for each in dates(text))
