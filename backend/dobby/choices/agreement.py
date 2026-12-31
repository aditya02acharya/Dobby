"""Whether the written recommendation is the one that code computed.

The agent marks the sentence that recommends with the number of the choice's own claim. Read from
where that marker is, never asked of a model.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from dobby.evidence.marks import statements

from .matter import Matter, named_in
from .swaying import Swaying
from .weighing import Weighed

_AGAINST = (
    r"(?:\bnot|n['’]t|\bnever|\bagainst|\bavoid|\bnicht|\bgegen|\bkeinesfalls)(?!\s+(?:only|nur)\b)"
)


@dataclass(frozen=True)
class Recommendation:
    """A marked place in a text."""

    words: str  # from the mark before it, or the start of its sentence, up to this one
    sentence: str
    paragraph: str


def marked(text: str, claim_number: int) -> list[Recommendation]:
    return [
        Recommendation(each.words, each.sentence, _paragraph(text, each.start))
        for each in statements(text)
        if each.claim_number == claim_number
    ]


def disagreement(matter: Matter, found: Iterable[Recommendation]) -> str:
    """What the first of them says that the result does not. Empty when they agree."""
    weighed = Weighed(matter)
    swaying = Swaying(weighed)
    return next(filter(None, (_problem(weighed, swaying, each) for each in found)), "")


def _problem(weighed: Weighed, swaying: Swaying, found: Recommendation) -> str:
    matter, winner = weighed.matter, weighed.winner
    options = [each.name for each in matter.options]
    named = named_in(found.words, options) or named_in(found.sentence, options)
    if matter.of_people:
        return f"The text recommends {named[0]}. A person decides that." if len(named) == 1 else ""
    if len(named) > 1:
        return "The sentence that recommends names more than one option."
    if not named:
        return f"The sentence that recommends does not name {winner.name}." if winner else ""
    [chosen] = named
    if _advises_against(chosen, found.words) or _advises_against(chosen, found.sentence):
        return f"The sentence that recommends speaks against {chosen}. Say which one to take."
    instead = matter.instead
    said_why = instead is not None and instead.option == chosen
    if winner is None:
        return "" if said_why else f"The text recommends {chosen}, and nothing comes first here."
    beside = named_in(found.paragraph, options)
    if chosen != winner.name:
        if said_why and winner.name in beside:
            return ""
        return f"The text recommends {chosen}, and {winner.name} comes first here."
    if swaying.is_close and weighed.rivals and not set(beside) - {chosen}:
        nearest = weighed.rivals[0].name
        return f"The text recommends {chosen} without saying how near {nearest} comes."
    return ""


def _advises_against(option: str, text: str) -> bool:
    """ "Do not take Kranz" names Kranz too."""
    against = rf"{_AGAINST}\s+(?:\w+\s+){{0,3}}{re.escape(option.casefold())}(?!\w)"
    return re.search(against, text.casefold()) is not None


def _paragraph(text: str, at: int) -> str:
    start, end = text.rfind("\n\n", 0, at) + 1, text.find("\n\n", at)
    return text[start : end if end >= 0 else len(text)]
