"""Differences that change what a passage says, however alike the words look.

One wrong digit in a hundred characters scores 99 %, and a dropped "not" 97 %. These guards read
the figures, dates, negations and hedges themselves. A warning is a sentence for the agent and the
reader; the reviewer still decides whether the passage supports the claim.
"""

import re
from collections import Counter
from collections.abc import Sequence
from decimal import Decimal

from rapidfuzz.distance import Opcodes
from rapidfuzz.distance.Indel import opcodes

from .figures import Figure, Moment, dates, figures, spelled_figures

_NEGATION = re.compile(
    r"\b(?:not(?!\s+only)|never|neither|nor|without|cannot|nobody|nothing|none|hardly|barely|"
    r"no(?!\.?\s*\d)|fail(?:s|ed)?\s+to|nicht(?!\s+nur)|kein\w*|ohne|nie(?:mals|mand\w*)?|nichts|weder|"
    r"ne|pas|jamais|sans|aucune?|rien|niet|geen|zonder|nooit|niets|não|nunca)\b"
    r"|n['’]t\b",
    re.IGNORECASE,
)
_UNSETTLED = re.compile(
    r"\b(?:(?-i:may)|might|could|possibl[ey]|perhaps|probabl[ey]|likely|suggests?|appears?|seems?|"
    r"estimate[sd]?|provisional|preliminary|expect(?:s|ed)?|forecasts?|projected|plan(?:s|ned)?|"
    r"target(?:s|ed)?|proposed|intends?|aims?|would|alleged(?:ly)?|reported(?:ly)?|unconfirmed|"
    r"if|unless|provided\s+that|subject\s+to)\b",
    re.IGNORECASE,
)
_APPROXIMATE = re.compile(
    r"(?:\b(?:about|around|approximately|roughly|nearly|almost|some|up\s+to|at\s+least|at\s+most|"
    r"more\s+than|less\s+than|fewer\s+than|over|under|circa|ca\.?)\s+|[~≈]\s?)(?=[$€£]?\d)",
    re.IGNORECASE,
)
_UP = re.compile(
    r"\b(?:rose|rises?|risen|increas\w+|grew|grows?|growth|gain(?:s|ed)?|climbed|higher|improv\w+)\b",
    re.IGNORECASE,
)
_DOWN = re.compile(
    r"\b(?:fell|falls?|fallen|decreas\w+|declin\w+|drop(?:s|ped)?|shrank|lower|reduc\w+|worsen\w+)\b",
    re.IGNORECASE,
)
_WAY_OF_SPEAKING = 3  # "one of them", "both the two", "all three"
_BELOW_ZERO = re.compile(
    r"\b(?:loss(?:es)?|lost|deficits?|negative|minus|below|shortfall|verlust\w*|perte\w*)\b",
    re.IGNORECASE,
)
_CLAUSE_STARTS = re.compile(r"[.!?;:…]|,\s|\n\s*\n")
_CONDITION = re.compile(
    r"\W{0,3}(unless|if|provided\s+that|subject\s+to|except|but\s+not)\b", re.IGNORECASE
)


def negation(text: str) -> str:
    """The first word in it that denies something, such as "not", or nothing."""
    found = _NEGATION.search(text)
    return found.group() if found else ""


def clause_before(text: str, position: int) -> str:
    """What stands between the beginning of the clause and `position`."""
    return _CLAUSE_STARTS.split(text[:position])[-1]


def quote_warnings(quote: str, passage: str, *, elided: bool = False) -> list[str]:
    """What the quote says differently from the passage it was matched with.

    An elided quote leaves words out with "…", and may leave out figures and dates with them.
    """
    warnings = []
    ours = figures(quote) + spelled_figures(quote)
    theirs = figures(passage) + spelled_figures(passage)
    if _values(ours) - _values(theirs) or (not elided and _values(theirs) - _values(ours)):
        warnings.append(
            f"Number differs: the quote has {_listed(ours)}, the source has {_listed(theirs)}."
        )
    elif not elided and [figure.unit for figure in ours] != [figure.unit for figure in theirs]:
        warnings.append(
            f"Unit differs: the quote has {_listed(ours)}, the source has {_listed(theirs)}."
        )
    ours_dated, theirs_dated = _readings(dates(quote)), _readings(dates(passage))
    if ours_dated - theirs_dated or (not elided and theirs_dated - ours_dated):
        warnings.append(
            f"Date differs: the quote has {_listed(dates(quote))}, "
            f"the source has {_listed(dates(passage))}."
        )
    if warning := _word_warning("Negation", _NEGATION, quote, passage):
        warnings.append(warning)
    if warning := _word_warning("Certainty", _UNSETTLED, quote, passage):
        warnings.append(warning)
    return warnings


def claim_warnings(claim: str, passage: str, *, settled: bool = True) -> list[str]:
    """What the claim says differently from one passage, apart from its figures and dates.

    `settled` is False for estimates and interpretations, which are labelled as such.
    """
    warnings = []
    claimed, stated = _NEGATION.search(claim), _NEGATION.search(passage)
    if claimed and not stated:
        warnings.append(f"Negation differs: only the claim has “{claimed.group()}”.")
    elif stated and not claimed:
        warnings.append(f"Negation differs: only the passage has “{stated.group()}”.")
    hedge = _UNSETTLED.search(passage)
    if settled and hedge and not _UNSETTLED.search(claim):
        warnings.append(
            f"Certainty differs: the passage says “{hedge.group()}”, the claim leaves no doubt."
        )
    limit = _APPROXIMATE.search(passage)
    if settled and limit and figures(claim) and not _APPROXIMATE.search(claim):
        warnings.append(
            f"Precision differs: the passage says “{limit.group().strip()}”, the claim does not."
        )
    up, down = _UP.search(claim), _DOWN.search(claim)
    source_up, source_down = _UP.search(passage), _DOWN.search(passage)
    if up and not down and source_down and not source_up:
        warnings.append(_direction(up, source_down))
    elif down and not up and source_up and not source_down:
        warnings.append(_direction(down, source_up))
    elif not down and not claimed and (loss := _lost_minus(claim, passage)):
        warnings.append(f"Direction differs: the passage has {loss.text}, the claim no minus.")
    return warnings


def _lost_minus(claim: str, passage: str) -> Figure | None:
    """A negative figure of the passage that the claim gives as if it were positive."""
    if _BELOW_ZERO.search(claim):
        return None
    ours, theirs = figures(claim), figures(passage)
    return next(
        (
            other
            for other in theirs
            if other.negative
            and any(mine.agrees(other) and not mine.negative for mine in ours)
            and not any(mine.agrees(other) and mine.negative for mine in ours)
            and not any(third.agrees(other) and not third.negative for third in theirs)
        ),
        None,
    )


def speaks_of_less(text: str) -> bool:
    """Whether the words already say that a number is below zero, or by how much something fell."""
    return bool(_DOWN.search(text) or _BELOW_ZERO.search(text))


def surrounding_warnings(before: str, passage: str, after: str) -> list[str]:
    """Words next to the quote that turn it round: "It is not true that", "unless"."""
    ahead = clause_before(before, len(before))
    if (found := _NEGATION.search(ahead)) and not _NEGATION.search(passage):
        return [f"Left out: the source says “{found.group()}” just before these words."]
    if (found := _UNSETTLED.search(ahead)) and not _UNSETTLED.search(passage):
        return [f"Left out: the source says “{found.group()}” just before these words."]
    if found := _CONDITION.match(after):
        return [f"Left out: the source goes on with “{found.group(1)}” after these words."]
    return []


def figure_warnings(claim: str, passages: Sequence[str], context: str = "") -> list[str]:
    """Figures and dates of the claim that none of its passages contain.

    `context` is the text around the passages: a year or a unit is often in the heading above.
    """
    text = "\n".join(passages)
    stated = figures(text)
    known = stated + spelled_figures(text)
    nearby = figures(context)
    approximate = _APPROXIMATE.search(claim) is not None
    found = [_figure_warning(figure, known, nearby, approximate) for figure in figures(claim)]
    found += [_spelled_warning(figure, known + nearby) for figure in spelled_figures(claim)]
    warnings = [warning for warning in found if warning]
    dated = dates(text)
    for moment in dates(claim):
        if any(moment.agrees(other) for other in dated + dates(context)):
            continue
        other = f"has {_listed(dated)}" if dated else "does not mention it"
        warnings.append(f"Date differs: the claim has {moment.text}, the passage {other}.")
    return warnings


def _figure_warning(
    figure: Figure, known: list[Figure], nearby: list[Figure], approximate: bool
) -> str:
    same = [other for other in known if figure.agrees(other)]
    if any(not figure.unit or not other.unit or figure.unit == other.unit for other in same):
        return ""
    if same:
        return f"Unit differs: the claim has {figure.text}, the passage has {same[0].text}."
    if approximate and any(figure.rounds(other) for other in known):
        return ""
    if any(figure.bare & other.bare and other.is_bare for other in known):
        return f"Scale not shown: the claim has {figure.text}, the passage only the bare number."
    if rounded := next((other for other in known if figure.rounds(other)), None):
        return f"Rounded silently: the claim has {figure.text}, the passage {rounded.text}."
    if any(figure.agrees(other) for other in nearby):
        return f"Number outside the quote: {figure.text} is near the passage but not in it."
    if known:
        return f"Number differs: the claim has {figure.text}, the passage has {_listed(known)}."
    return f"Number differs: the claim has {figure.text}, the passage has no number."


def _spelled_warning(figure: Figure, known: list[Figure]) -> str:
    """Milder than for digits, because "the two sides" is a way of speaking."""
    if not known or max(figure.values) <= _WAY_OF_SPEAKING or any(map(figure.agrees, known)):
        return ""
    return f"Not in the passage: the claim has “{figure.text}”, the passage has {_listed(known)}."


def differing_words(quote: str, passage: str) -> str:
    """The first few words that differ, for a near match."""
    ours, theirs = quote.split(), passage.split()
    changes = []
    steps: Opcodes = opcodes(
        [word.strip(".,;:").casefold() for word in ours],
        [word.strip(".,;:").casefold() for word in theirs],
    )
    for step in steps:
        if step.tag == "delete":
            changes.append(f"without “{' '.join(ours[step.src_start : step.src_end])}”")
        elif step.tag != "equal":
            changes.append(f"with “{' '.join(theirs[step.dest_start : step.dest_end])}”")
    return ", ".join(changes[:4])


def _values(found: list[Figure]) -> Counter[tuple[frozenset[Decimal], bool]]:
    return Counter((figure.values, figure.negative) for figure in found)


def _readings(found: list[Moment]) -> set[frozenset[tuple[int, int, int]]]:
    return {moment.readings for moment in found}


def _listed(found: Sequence[Figure | Moment]) -> str:
    texts = list(dict.fromkeys(item.text for item in found))
    if not texts:
        return "none"
    more = f" and {len(texts) - 4} more" if len(texts) > 4 else ""
    return ", ".join(texts[:4]) + more


def _word_warning(name: str, pattern: re.Pattern[str], quote: str, passage: str) -> str:
    ours = Counter(match.group().casefold() for match in pattern.finditer(quote))
    theirs = Counter(match.group().casefold() for match in pattern.finditer(passage))
    if missing := theirs - ours:
        return f"{name} differs: the source has “{next(iter(missing))}”, the quote leaves it out."
    if added := ours - theirs:
        return f"{name} differs: the quote has “{next(iter(added))}”, the source does not."
    return ""


def _direction(claim: re.Match[str], passage: re.Match[str]) -> str:
    return f"Direction differs: the claim says “{claim.group()}”, the passage “{passage.group()}”."
