"""What may not count in a choice, and what cannot be compared as a share."""

import re
from collections.abc import Sequence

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
# A week of the year or a time of day, which are counted from no zero that means anything. "In week
# 6 after the order" is a time to wait, "40 a week" a rate, and "11 kW" a power.
_WEEKS, _HOURS = range(1, 54), range(25)
_IN_THE_YEAR = (
    r"(?<!per )(?<!a )(?<!each )(?<!every )(?<!one )(?<!pro )(?<!je )(?<!die )(?<!\d )(?<!\d)"
    r"\b(?:calendar\s+weeks?|weeks?|(?-i:KW|CW)|kalenderwochen?|woche)\s*(?:no\.?\s*)?"
)
_FROM_THEN_ON = (
    r"(?!,?\s+(?:after|from|following|counted|of\s+the\s+(?:project|work)|nach|ab|seit)\b)"
)
# "3 am Standort Berlin" is German for three at a place.
_BEFORE_NOON = r"a\.?m\b(?-i:(?!\s+(?!Mon|Tue|Wed|Thu|Fri|Sat|Sun)[A-ZÄÖÜ]))"
_ON_THE_CLOCK = rf"\s*(?:o['’]?clock\b|uhr\b|p\.?m\b|{_BEFORE_NOON})"
_IS_A_MOMENT = re.compile(
    r"\b(?:calendar week|week (?:of the year|number)|(?:delivery|start|arrival) week|kalenderwoche"
    r"|(?:liefer|start)woche|o['’]?clock|uhr|uhrzeit|time of (?:the )?day)\b",
    re.IGNORECASE,
)
# "£300 pm" is a price for a month, and "8" of eight desks has nothing to do with "opens at 8:00".
_OF_TIME = re.compile(
    r"(?:weeks?|kw|cw|wochen?|days?|tage?|hours?|hrs?|h|stunden?|std|[ap]\.?m\.?)?", re.IGNORECASE
)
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


def refuse_without_zero(criterion: Criterion, given: Sequence[tuple[Value, str]]) -> None:
    """Shares only mean something for what is counted from zero: the year 2020 is not a hundredth
    less than 2041, and 99.9 % of the time is not nearly the same as 99 %."""
    known = [end for value, _ in given if value.is_known for end in value.ends]
    if not known or criterion.unit == YES_OR_NO:
        return
    if all(each.is_integer() and int(each) in _YEARS for each in known) and not criterion.unit:
        raise Invalid(
            f"“{criterion.name}” is given in calendar years, which cannot be compared as shares. "
            "Give the age or the time until then."
        )
    is_said_so = _OF_TIME.fullmatch(criterion.unit.strip()) and any(
        _is_moment(end, words) for value, words in given if value.is_known for end in value.ends
    )
    if is_said_so or _IS_A_MOMENT.search(f"{criterion.name} {criterion.unit}"):
        raise Invalid(
            f"“{criterion.name}” is given as weeks of the year or times of day, which cannot be "
            "compared as shares. Give the time until then or how long it lasts, or whether it is "
            "early enough as a yes or no."
        )
    if criterion.unit == "%" and criterion.better == "high" and min(known) >= _NEARLY_ALL:
        raise Invalid(
            f"“{criterion.name}” is nearly 100 % for all of them, so the differences would vanish. "
            "Give what is missing to 100 %, with better: low."
        )


def _is_moment(end: float, words: str) -> bool:
    """Whether the words that a value rests on have it as "week 26", "9:30" or "9 am", and nowhere
    as a number of something."""
    whole, minutes = int(end), round(end % 1 * 60)
    number = rf"(?<![\w.,:])0?{whole}"
    ways = []
    if minutes == 0 and whole in _WEEKS:
        ways.append(rf"{_IN_THE_YEAR}0?{whole}(?![\w%]|[.,]\d){_FROM_THEN_ON}")
    if whole in _HOURS:
        exact = f"{minutes:02}" if minutes else r"[0-5]\d"
        ways.append(rf"{number}:{exact}(?!\d|:|\s*(?:h|hours?|hrs?|std|stunden)\b)")
        ways += [number + _ON_THE_CLOCK] if minutes == 0 else []
    if not ways:
        return False
    rest, found = re.subn("|".join(ways), " ", words, flags=re.IGNORECASE)
    return found > 0 and not re.search(rf"{number}(?![\w:]|[.,]\d)", rest)
