"""What a check is.

Every check is a small class that says what it proves in words a person understands. `applies`
decides from records alone, never from the contents of a file, so that nothing written into a
deliverable can make a check go away.
"""

from abc import ABC, abstractmethod
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from enum import IntEnum, StrEnum
from typing import TYPE_CHECKING, ClassVar

from dobby.contract import CheckMethod, CheckStatus, DeliverableKind, Proof, Spot
from dobby.core.errors import DobbyError
from dobby.organisation.access import Authority

from .records import Subject

if TYPE_CHECKING:
    from .context import CheckContext


class Scope(StrEnum):
    """What one row of a check is about."""

    DELIVERABLE = "deliverable"
    CLAUSE = "clause"
    JOB = "job"


class Stage(IntEnum):
    """Cheap checks run first. Later stages can read what earlier ones measured."""

    CODE = 1
    SANDBOX = 2
    REVIEW = 3


class Watch(StrEnum):
    """What a check looked at. When one of these changes, its result no longer counts."""

    FILE = "file"  # the current version of its deliverable, or of those its clause names
    EVERY_FILE = "every_file"
    NAMES = "names"  # of all files
    CLAUSE = "clause"
    BRIEF = "brief"  # the request, the active clauses, answers and later instructions
    PURPOSE = "purpose"  # what the result is for and who reads it
    CLAIMS = "claims"  # claims in this deliverable, with their passages
    SUPPORT = "support"  # what the reviewer said about those passages
    CONFLICTS = "conflicts"
    FACTS = "facts"
    SOURCES = "sources"
    SUPPLIED = "supplied"  # files the person gave
    OPENED = "opened"  # which of those were read
    LIMITS = "limits"
    ACTIONS = "actions"
    LOCKS = "locks"
    STANDING = "standing"
    USES = "uses"  # what each item of the material is for, and whether it may be quoted
    PARTS = "parts"  # how much of the material was read
    PROMISES = "promises"  # what a deliverable promises about the material
    REPRODUCTIONS = "reproductions"
    CHOICES = "choices"  # what comes first in each, and whether it is close
    RULES = "rules"  # those read from material that has to be followed
    HEADLINE = "headline"  # the sentence with which the lead handed in
    ABOVE = "above"  # all it said then, where a changed copy has no place for it


@dataclass(frozen=True)
class CheckResult:
    status: CheckStatus  # PASSED, FAILED or COULD_NOT_RUN
    summary: str  # one or two sentences for a person
    proofs: Sequence[Proof] = ()
    resolution: str = ""  # what would close the gap; empty uses the check's own
    reviewer: str = ""  # the model that judged it
    same_model_review: bool = False
    # Why it could not run, if it may later: something was down, or it wants money or a model.
    needs: DobbyError | None = None
    shows: str = ""  # what it proved about this result, in one sentence a person cares about
    not_tried: Sequence[str] = ()  # what nobody tried, in the same kind of words
    lacks: Sequence[str] = ()  # packages that are not here, which is why it could not run
    # For the person who decides about it, where that says more than `gap_words` has for the check:
    plain: str = ""  # what is wrong in the result
    to_do: str = ""  # what they can do about it
    spots: Sequence[Spot] = ()  # where in the files it is
    # What it is about: "claim:12", "conflict:<id>", "fact:<key>". Findings that share one of these
    # have one cause.
    about: Sequence[str] = ()
    other_reading: str = ""  # of its line, if the result hangs on it
    own_fault: bool = False  # Dobby failed to make it, and nothing is known against the work


def passed(summary: str, *proofs: Proof) -> CheckResult:
    return CheckResult(CheckStatus.PASSED, summary, proofs)


def failed(
    summary: str, *proofs: Proof, resolution: str = "", plain: str = "", to_do: str = ""
) -> CheckResult:
    return CheckResult(CheckStatus.FAILED, summary, proofs, resolution, plain=plain, to_do=to_do)


def could_not_run(
    summary: str,
    *proofs: Proof,
    resolution: str = "",
    lacks: Sequence[str] = (),
    plain: str = "",
    to_do: str = "",
) -> CheckResult:
    return CheckResult(
        CheckStatus.COULD_NOT_RUN,
        summary,
        proofs,
        resolution,
        lacks=lacks,
        plain=plain,
        to_do=to_do,
    )


class Checker(ABC):
    """One registered check. Instances hold no state."""

    key: ClassVar[str]  # stored in `checks.runner`; never reused for something else
    name: ClassVar[str]
    description: ClassVar[str]
    closes_when: ClassVar[str]  # completes the sentence "Closes when …"
    method: ClassVar[CheckMethod] = CheckMethod.CODE
    stage: ClassVar[Stage] = Stage.CODE
    scope: ClassVar[Scope] = Scope.DELIVERABLE
    kinds: ClassVar[frozenset[DeliverableKind]] = frozenset(DeliverableKind)  # as in `nature`
    watches: ClassVar[frozenset[Watch]] = frozenset({Watch.FILE})
    settles: ClassVar[frozenset[Watch]] = frozenset()  # what running it writes itself
    disclosed: ClassVar[bool] = False  # what it found is told with the result, even if it passed
    proves_useful: ClassVar[bool] = False  # when it fails, the deliverable is worth nothing
    waive_needs: ClassVar[Authority] = Authority.CHANGE
    is_theirs: ClassVar[bool] = False  # what it finds is about what may be used or done
    # Of one that watches actions: it judges what would go out, and not what became of it.
    before_sending: ClassVar[bool] = False
    # It reads the whole for whatever else may be wrong. When nobody could be had to do that, the
    # job can still be complete, and says so.
    is_second_opinion: ClassVar[bool] = False
    # The versions of the rules (`jobs.rules_version`) that ask for it. A job that ended under
    # earlier ones is still judged by those, whatever is added here.
    since: ClassVar[int] = 1
    until: ClassVar[int | None] = None

    def is_asked_for(self, rules_version: int) -> bool:
        return self.since <= rules_version and (self.until is None or rules_version <= self.until)

    def applies(self, subject: Subject) -> bool:
        return subject.deliverable is None or bool(subject.kinds & self.kinds)

    @abstractmethod
    async def run(self, ctx: CheckContext) -> CheckResult:
        """Raise `CannotCheck` when the check could not be made. That is never a pass."""


@dataclass(frozen=True)
class Registry:
    checkers: Sequence[Checker]

    def __post_init__(self) -> None:
        if len({checker.key for checker in self.checkers}) != len(self.checkers):
            raise ValueError("Two checks share a key.")

    def __iter__(self) -> Iterator[Checker]:
        return iter(self.checkers)
