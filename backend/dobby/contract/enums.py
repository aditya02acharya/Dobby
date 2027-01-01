"""Vocabulary shared by the database, the engine, the API and the web app."""

from enum import StrEnum
from typing import Annotated

from pydantic import WithJsonSchema


class Phase(StrEnum):
    """Where a job is in its life. Only the engine moves a job between phases."""

    TRIAGE = "triage"
    BRIEF = "brief"
    WORK = "work"
    CHECK = "check"
    DONE = "done"


class JobStatus(StrEnum):
    """What a job is doing now. The last four are outcomes; only the completion gate writes them."""

    QUEUED = "queued"
    RUNNING = "running"
    WAITING = "waiting"  # blocked on a person: question, approval, budget or model choice
    PAUSED = "paused"
    COMPLETE = "complete"
    PARTIAL = "partial"
    BLOCKED = "blocked"
    CANCELLED = "cancelled"


FINAL_STATUSES = frozenset(
    {JobStatus.COMPLETE, JobStatus.PARTIAL, JobStatus.BLOCKED, JobStatus.CANCELLED}
)


class JobMode(StrEnum):
    DIRECT = "direct"  # a straightforward question, answered without a full brief
    SUBSTANTIAL = "substantial"


class DeliverableKind(StrEnum):
    """The rows of the specification's deliverable table (section 7). What a result is, and not what
    it looks like: that follows from its file, and from where it is `Used`."""

    ANSWER = "answer"
    DOCUMENT = "document"
    SLIDES = "slides"
    SPREADSHEET = "spreadsheet"
    ANALYSIS = "analysis"
    SOFTWARE = "software"
    PROCESS = "process"
    DESIGN = "design"
    EXPERIMENT = "experiment"
    MONITORING = "monitoring"
    INTERACTIVE = "interactive"  # one page to learn from or to use; only in older jobs


# Of something new. The rest is only in jobs that have it, so nobody is offered it.
_WANTED = [each.value for each in DeliverableKind if each != DeliverableKind.INTERACTIVE]
WantedKind = Annotated[DeliverableKind, WithJsonSchema({"type": "string", "enum": _WANTED})]


class Used(StrEnum):
    """Where somebody uses a result, which decides what the app offers first."""

    HERE = "here"  # in Dobby: read, looked at, or tried out
    PAPER = "paper"  # printed
    ELSEWHERE = "elsewhere"  # its file, in another program


class MaterialUse(StrEnum):
    """What a person handed something over for. Code enforces each of them."""

    FACTS = "facts"  # its statements may be quoted
    CHANGE = "change"  # the result is a changed copy of it
    LOOK = "look"  # its colours, letters and layouts are taken; its words stay out
    FOLLOW = "follow"  # the result is judged against its rules
    BACKGROUND = "background"  # read, and never quoted


class UseOrigin(StrEnum):
    DEFAULT = "default"
    GUESSED = "guessed"  # by Dobby, from the type of file and the words around it
    CHOSEN = "chosen"  # by a person; for rules to follow, also in the words of the request
    INFERRED = "inferred"  # by a model, once the job had started: an assumption like any other


class ClauseOrigin(StrEnum):
    """Who worded a line. Whether a person said something is decided in `sources.said`."""

    READ = "read"  # a model worded it, from words of the person that stand beside it
    WRITTEN = "written"  # a person typed or reworded it
    CONFIRMED = "confirmed"  # Dobby supplied it, and a person said yes
    KEPT = "kept"  # from a sentence somebody kept for all jobs
    ASSUMED = "assumed"  # no words of the person carry it


class Effect(StrEnum):
    """What would come out differently if a guess were wrong, the heaviest first."""

    RECIPIENT = "recipient"
    COST = "cost"
    RESULT = "result"
    LITTLE = "little"


class EndedBy(StrEnum):
    """Why the work stopped, whatever the checks then said about it."""

    HANDED_IN = "handed_in"
    SILENT = "silent"  # the agent said nothing more
    STUCK = "stuck"  # the same steps again, after a warning and a fresh start
    FINISH = "finish"  # a person took what there was
    DEADLINE = "deadline"
    NEXT_RUN = "next_run"  # of standing work: the next occasion had come
    CANCELLED = "cancelled"


class Act(StrEnum):
    """What a ready answer to a question about an ended job does."""

    SETTLE = "settle"  # nothing in the work changes, and the matter is closed
    CHANGE = "change"  # the next round changes the work
    HAND_OVER = "hand_over"  # opens the field for words and files; the next round uses them
    PROPOSE = "propose"  # the next round puts an action before a person, to approve
    GO_ON = "go_on"  # a limit ended the work: the next round is all it takes, and starts at once
    HAPPENED = "happened"  # settles an action of which nobody knew what became
    DID_NOT_HAPPEN = "did_not_happen"


class Standing(StrEnum):
    """Whether what a person said still binds the agents."""

    IN_FORCE = "in_force"
    COVERED = "covered"  # the lines of the brief say it now
    WITHDRAWN = "withdrawn"


class RoundStatus(StrEnum):
    OPEN = "open"
    DONE = "done"
    SET_ASIDE = "set_aside"  # stopped, and the result of an earlier round was kept


class Verb(StrEnum):
    """Kinds of authority. Permission for one never implies another."""

    INSPECT = "inspect"
    DRAFT = "draft"
    CHANGE = "change"
    SHARE = "share"
    PUBLISH = "publish"
    SPEND = "spend"


class Permission(StrEnum):
    ALLOW = "allow"
    ASK = "ask"
    DENY = "deny"


class SourceMode(StrEnum):
    OPEN = "open"  # web and supplied material
    SUPPLIED_ONLY = "supplied_only"  # web tools are removed, not merely discouraged


class SourceKind(StrEnum):
    WEB = "web"
    FILE = "file"
    TOOL = "tool"
    PERSON = "person"


class ClaimKind(StrEnum):
    FINDING = "finding"
    ESTIMATE = "estimate"
    INTERPRETATION = "interpretation"
    CALCULATION = "calculation"
    UNKNOWN = "unknown"


class Located(StrEnum):
    """Did the quoted passage occur in the stored source? Decided by code."""

    EXACT = "exact"
    NORMALISED = "normalised"
    NEAR = "near"
    NOT_FOUND = "not_found"


class Support(StrEnum):
    """Does the passage support the claim? Judged by a reviewer that never sees the worker's story."""

    NOT_JUDGED = "not_judged"
    SUPPORTED = "supported"
    PARTIAL = "partial"
    OVERSTATED = "overstated"
    INSUFFICIENT = "insufficient"
    CONTRADICTED = "contradicted"
    ERROR = "error"


class CheckMethod(StrEnum):
    CODE = "code"
    REVIEW = "review"  # judged by a model


class CheckStatus(StrEnum):
    NOT_RUN = "not_run"
    RUNNING = "running"
    PASSED = "passed"
    FAILED = "failed"
    COULD_NOT_RUN = "could_not_run"
    WAIVED = "waived"  # a person accepted the gap; always disclosed
    STALE = "stale"  # the thing it checked has changed since


class ActionStatus(StrEnum):
    PROPOSED = "proposed"
    APPROVED = "approved"
    DENIED = "denied"
    VOIDED = "voided"  # content, destination, terms or permission changed
    EXPIRED = "expired"
    EXECUTING = "executing"
    CONFIRMED = "confirmed"
    FAILED = "failed"
    UNKNOWN = "unknown"  # may or may not have happened; never repeated blindly


class CostBasis(StrEnum):
    REPORTED = "reported"
    COMPUTED = "computed"
    UNKNOWN = "unknown"


class SpendPurpose(StrEnum):
    TRIAGE = "triage"
    WORK = "work"
    DELEGATED = "delegated"
    REVIEW = "review"
    RETRY = "retry"
    SUMMARY = "summary"
    PROBE = "probe"
    LEARNING = "learning"
    CLOSING = "closing"  # writing down what there is before the work has to stop


class CommandKind(StrEnum):
    STEER = "steer"
    PAUSE = "pause"
    RESUME = "resume"
    FINISH = "finish"  # stop working, check what exists and deliver it
    CANCEL = "cancel"
    REVISE = "revise"  # reopen a finished job with a new instruction


class CommandTiming(StrEnum):
    NOW = "now"  # interrupt the current step
    AFTER_STEP = "after_step"


class CommandStatus(StrEnum):
    RECEIVED = "received"
    APPLIED = "applied"
    SUPERSEDED = "superseded"
    WITHDRAWN = "withdrawn"


class StrandRole(StrEnum):
    LEAD = "lead"
    ASSISTANT = "assistant"


class TriggerKind(StrEnum):
    CRON = "cron"
    ONCE = "once"
    WEBHOOK = "webhook"
    PAGE_CHANGE = "page_change"


class NotifyWhen(StrEnum):
    ALWAYS = "always"
    ON_CHANGE = "on_change"
    ON_PROBLEM = "on_problem"


class KeptAbout(StrEnum):
    RESULT = "result"  # what a result should be like: becomes a line of the brief
    METHOD = "method"  # a way of working: told to whoever leads the work


class Role(StrEnum):
    OWNER = "owner"
    APPROVER = "approver"
    MEMBER = "member"
    VIEWER = "viewer"


class Provenance(StrEnum):
    """Where a fact about a model came from."""

    GATEWAY = "gateway"
    CATALOG = "catalog"
    PROBE = "probe"
    LEARNED = "learned"  # inferred from an error seen in use
    PERSON = "person"
    UNKNOWN = "unknown"


class Profile(StrEnum):
    """How much scaffolding a model gets. Gates and checks are identical for both."""

    LEAN = "lean"
    GUIDED = "guided"
