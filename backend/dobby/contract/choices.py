"""A choice that the agent set out, and what code makes of it."""

from enum import StrEnum

from .base import Contract, Timestamp


class Importance(StrEnum):
    """How much a criterion counts for the person. Each step counts twice as much as the one
    before it."""

    NONE = "none"
    LITTLE = "little"
    SOME = "some"
    MUCH = "much"
    MOST = "most"


class ChoiceCriterion(Contract):
    name: str  # unique in its choice
    limit: str = ""  # what every option has to keep to, such as "at most 50,000 €"
    importance: Importance
    said: str = ""  # the person's words that say how much it counts
    set_by: str = ""  # who set it on the page. Empty, like `said`: Dobby assumed it
    limit_at: float | None = None  # where the limit lies on the scale of its values, 0 to 1
    less_is_better: bool | None = None  # None where nothing is measured


class ChoiceValue(Contract):
    text: str  # as a reader wants it: "8 to 14 weeks". Empty: nobody knows it
    claim: int | None = None  # the statement it comes from
    reason: str = ""  # or why Dobby judged it so
    at: list[float] = []  # its place on that scale, or both ends of a range. Empty: it has none


class ChoiceOption(Contract):
    name: str
    values: list[ChoiceValue]  # one for each criterion, in the same order
    out: str = ""  # which limit it does not keep to
    beaten_by: str = ""  # an option that is as good or better in everything


class Choice(Contract):
    """What comes out is computed whenever it is read, never stored and never taken from a model."""

    id: str
    number: int  # within the job
    question: str
    of_people: bool = False  # then nothing is ranked: a person decides about people
    criteria: list[ChoiceCriterion]
    options: list[ChoiceOption]  # as they rank, those that are out last
    winner: str | None = None  # None: nothing beats all the others
    close: bool = False  # something small, or something that is not known, could change it
    result: str  # one sentence each: what comes first,
    because: str = ""  # what decides that,
    would_change: str = ""  # and what would change it
    instead: str = ""  # which other option Dobby recommends all the same, and its reason
    text_says: str = ""  # where the written recommendation is another. Empty: they agree
    question_id: str | None = None  # what was asked about it, and is settled here at once
    changed_at: Timestamp


class ImportanceChange(Contract):
    criterion: str
    importance: Importance
