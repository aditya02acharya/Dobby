"""Rounds: the request, and every later addition to a job that had ended."""

from .base import Contract, Money, Timestamp
from .choices import Choice
from .enums import RoundStatus
from .jobs import Brief, Check, Conflict, JobDetail, Limits, Outcome


class ChangedPassages(Contract):
    """What a round changed in one file."""

    deliverable_id: str
    before: int | None  # version numbers; None: the file is new
    after: int
    changed: int = 0  # paragraphs, for text files
    of: int = 0
    first: list[str] = []  # beginnings of at most five of them


class Round(Contract):
    number: int
    status: RoundStatus
    by: str
    opened_at: Timestamp
    closed_at: Timestamp | None = None
    from_round: int | None = None  # it started from the state of that round
    command_id: str | None = None  # the revision; None for round 1
    text: str = ""  # its words; the request for round 1
    instructions: list[str] = []  # ids of the other commands of this round
    lines: list[int] = []  # added or changed in it
    files: list[ChangedPassages] = []
    materials: list[str] = []  # letters
    outcome: Outcome | None = None
    model: str
    spent_usd: Money
    working_seconds: int = 0


class RoundDetail(Round):
    """As it was when it ended."""

    brief: Brief
    limits: Limits
    checks: list[Check] = []
    choices: list[Choice] = []
    conflicts: list[Conflict] = []
    versions: dict[str, int] = {}  # deliverable id to version
    sources: list[int] = []  # numbers of the sources that existed


JobDetail.model_rebuild()
