"""What may not count in a choice, and what cannot be compared as a share."""

import re

from dobby.core.errors import Invalid

from .matter import YES_OR_NO, Criterion, Value

# English and German, by how they begin. What nobody says about a thing is refused in any choice.
_OF_PEOPLE_ONLY = re.compile(
    r"\b(?:ethnic|ethnisch|ethnie|skin colou?r|hautfarbe|religi|nationality|nationalit|gender|"
    r"geschlecht|sexual|sexuell|pregnan|schwanger|marital|married|familienstand|verheiratet|"
    r"foreigner|ausländer|immigrant|migrant|trade union|gewerkschaft|political (?:view|opinion|"
    r"party)|politische|disabilit|behinderung|genetic|genetisch)\w*",
    re.IGNORECASE,
)
# Unless the thing is made for it: a hall with disability access, an insurance with pregnancy cover.
_MADE_FOR_IT = re.compile(
    r"\b(?:access|cover|care|insurance|leave|tests?|testing|toilets?|parking)\b", re.IGNORECASE
)
# "Age" is fair to ask of a boiler and not of an applicant. Whole words, because "healthcare",
# "childcare", "language" and "agency" are about the work.
_WHEN_OF_PEOPLE = re.compile(
    r"\b(?:ages?|aged|alter|(?:how|years) old|young|younger|youth|older|jung|jünger|älter|races?|"
    r"racial|rasse|sex|gender|origins?|herkunft|birth\w*|geburt\w*|child|children|kids?|kinder|"
    r"kinderlos|childless|family|families|familie|health|healthy|gesundheit|gesund|ill|illness\w*|"
    r"sick|sickness|krank\w*|disabled|behindert\w*|accents?|akzent|citizenship|staatsangehörig\w*|"
    r"mother tongue|native speakers?|muttersprach\w*|appearance|aussehen|looks|attractive\w*|"
    r"faith|glaube)\b",
    re.IGNORECASE,
)
# A person among others to pick from, not a thing about them such as "employee benefits".
_PICKS_PEOPLE = re.compile(
    r"\b(?:which|welche[rnms]?)\b(?:"
    r"(?:\s+\w+){0,5}?\s+(?:applicant|tenant|flatmate|employee|colleague|nanny|nannie|babysitter|"
    r"intern|person|bewerber|mieter|mitbewohner|mitarbeiter|kolleg)|"
    # "Database candidates" are none.
    r"(?:\s+(?:of|the|der|den|von|two|three|four|five|zwei|drei|vier|fünf|\d+))*"
    r"\s+(?:candidate|kandidat)"
    r")\w{0,4}(?=\s*(?:\?|$)|\s+(?:should|shall|do|to|is|would|will|soll|sollen|sollten)\b)",
    re.IGNORECASE,
)
_YEARS = range(1900, 2101)
_NEARLY_ALL = 90  # percent


def refuse_protected(criterion: Criterion, *, of_people: bool) -> None:
    words = criterion.name
    if of_people:
        found = _OF_PEOPLE_ONLY.search(words) or _WHEN_OF_PEOPLE.search(words)
    else:
        found = _OF_PEOPLE_ONLY.search(words) and not _MADE_FOR_IT.search(words)
    if found:
        raise Invalid(
            f"“{words}” may not count in a choice: it says who somebody is. Name what is really "
            "needed instead, such as “step-free access” or “speaks Polish at work”, or leave it "
            "out and say so."
        )


def refuse_ranking_of_people(question: str, *, of_people: bool) -> None:
    if not of_people and _PICKS_PEOPLE.search(question):
        raise Invalid(
            f"“{question}” is about persons. Set people to true: they are set out, and a person "
            "decides."
        )


def refuse_without_zero(criterion: Criterion, values: list[Value]) -> None:
    """Shares only mean something for what is counted from zero: the year 2020 is not a hundredth
    less than 2041, and 99.9 % of the time is not nearly the same as 99 %."""
    known = [end for value in values if value.is_known for end in value.ends]
    if not known or criterion.unit == YES_OR_NO:
        return
    if all(each.is_integer() and int(each) in _YEARS for each in known) and not criterion.unit:
        raise Invalid(
            f"“{criterion.name}” is given in calendar years, which cannot be compared as shares. "
            "Give the age or the time until then."
        )
    if criterion.unit == "%" and criterion.better == "high" and min(known) >= _NEARLY_ALL:
        raise Invalid(
            f"“{criterion.name}” is nearly 100 % for all of them, so the differences would vanish. "
            "Give what is missing to 100 %, with better: low."
        )
