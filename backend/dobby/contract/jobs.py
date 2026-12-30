"""Jobs: the brief, limits, deliverables, evidence, checks, approvals and spending."""

from typing import Annotated, Any, Self

from pydantic import AfterValidator, Field, model_validator
from pydantic_core import PydanticCustomError

from .base import Amount, Contract, Money, Timestamp
from .enums import (
    ActionStatus,
    CheckMethod,
    CheckStatus,
    ClaimKind,
    ClauseOrigin,
    CommandKind,
    CommandStatus,
    CommandTiming,
    CostBasis,
    DeliverableKind,
    JobMode,
    JobStatus,
    LaneState,
    Located,
    Permission,
    Phase,
    SourceKind,
    SourceMode,
    SpendPurpose,
    StrandRole,
    Support,
    Verb,
)
from .material import FileInfo, Material, MaterialIn, Place, SheetPreview

# --- Limits -----------------------------------------------------------------


class Limits(Contract):
    """The limits in force. Each layer (organisation, person, job) may only narrow the one above."""

    budget_usd: Amount | None = None
    budget_firm: bool = True
    deadline_at: Timestamp | None = None
    working_minutes: int | None = Field(default=None, ge=1, le=366 * 24 * 60)
    source_mode: SourceMode = SourceMode.OPEN
    as_of: Timestamp | None = None  # ignore material published after this moment
    freshness_days: int | None = Field(default=None, ge=1, le=36_500)
    allowed_domains: list[str] = []
    blocked_domains: list[str] = []
    permissions: dict[Verb, Permission] = {}
    allowed_models: list[str] = []  # empty means any configured model
    model_locked: bool = False  # ask before switching away from the chosen model
    allow_unknown_price: bool = False
    require_no_training: bool = True  # only providers that do not train on the data


class LimitSource(Contract):
    """Names which layer set each limit, so the interface can say why it applies."""

    field: str
    layer: str  # "organisation" | "default" | "job" | "brief"
    clause_id: str | None = None  # the line of the brief that set it


class EffectiveLimits(Limits):
    sources: list[LimitSource] = []


# --- Brief ------------------------------------------------------------------


class Clause(Contract):
    id: str
    number: int
    text: str
    origin: ClauseOrigin
    required: bool = True
    active: bool = True
    how_checked: str = ""
    deliverable_ids: list[str] = []


class Brief(Contract):
    version: int = 0
    purpose: str = ""
    audience: str = ""
    success: str = ""
    clauses: list[Clause] = []


class Question(Contract):
    id: str
    text: str
    why: str
    options: list[str] = []
    blocking: bool
    assumption: str = ""  # what the agent does meanwhile
    answer: str | None = None
    asked_at: Timestamp
    answered_at: Timestamp | None = None


# --- Deliverables -------------------------------------------------------------


class DeliverableVersion(Contract):
    number: int
    author: str  # "agent" or a person's name
    note: str = ""
    created_at: Timestamp
    size_bytes: int
    sha256: str
    page_count: int = 0  # rendered preview pages; 0 means not rendered
    render_note: str = ""  # what the pages do not show, or why there are none


class LockedPassage(Contract):
    """Text a person wrote or approved. Later agent versions must keep it verbatim."""

    id: str
    text: str
    reason: str = ""
    removed: bool = False  # the person deleted this text; later agent versions must not restore it


class Deliverable(Contract):
    id: str
    kind: DeliverableKind
    title: str
    filename: str
    media_type: str
    current_version: int = 0
    versions: list[DeliverableVersion] = []
    locked: list[LockedPassage] = []
    stale_reason: str | None = None  # set when a linked fact changed elsewhere
    formats: list[str] = []  # what the current version can be downloaded as; the first is the best
    # What it promises, by the letters of the material.
    base: str | None = None  # it is a changed copy of this
    look: str | None = None  # it looks like this
    repairs: bool = False  # something in `base` was broken and has to work
    covers: list[str] = []  # it deals with all of these


class DeliverableContent(Contract):
    """Text of one version, when it has any. Binary files are viewed through rendered pages."""

    deliverable_id: str
    version: int
    media_type: str
    text: str | None
    marks: list["ClaimMark"] = []
    sheet: list[SheetPreview] = []


class ClaimMark(Contract):
    """The words of a deliverable that a claim stands behind: from the previous marker or the start
    of the sentence up to the claim's own marker.

    Offsets into `DeliverableContent.text`, in UTF-16 units, which is how JavaScript counts.
    """

    claim_number: int
    start: int
    end: int
    marker_end: int  # where `[^c12]` itself ends


class DiffPart(Contract):
    """Consecutive words that two versions share or not. All `after` joined give the new text."""

    kind: str  # "same" | "changed" | "added" | "removed"
    before: str = ""
    after: str = ""


class VersionDiff(Contract):
    deliverable_id: str
    before: int  # version numbers
    after: int
    parts: list[DiffPart] = []
    note: str = ""  # what the comparison cannot show, such as pictures


class Fact(Contract):
    """A value used in more than one place, so that a change can be traced to its dependants."""

    id: str
    key: str
    value: str
    unit: str = ""
    claim_id: str | None = None
    deliverable_ids: list[str] = []
    changed_at: Timestamp


# --- Evidence -----------------------------------------------------------------


class Source(Contract):
    id: str
    number: int  # stable within a job; shown as the citation number
    kind: SourceKind
    title: str
    author: str = ""
    publisher: str = ""
    published_at: Timestamp | None = None
    version: str = ""
    url: str | None = None
    file_id: str | None = None
    retrieved_at: Timestamp
    sha256: str
    private: bool = False
    size_chars: int = 0


class SourceText(Contract):
    source: Source
    text: str


class Evidence(Contract):
    id: str
    source_id: str
    quote: str
    locator: str = ""  # page, section, table or cell
    start: int | None = None  # offsets into the stored source text
    end: int | None = None
    before: str = ""  # a little of the source on each side of the passage
    after: str = ""
    located: Located
    support: Support = Support.NOT_JUDGED
    support_note: str = ""
    warnings: list[str] = []  # e.g. "number differs", "negation differs"
    reviewer: str = ""  # model that judged it
    same_model_review: bool = False
    judged_words: str = ""  # the wording that was judged; a different one needs a new judgement


class Claim(Contract):
    """Referenced from deliverable text as a footnote marker, `[^c12]` for number 12."""

    id: str
    number: int
    text: str
    kind: ClaimKind
    working: str = ""  # how a calculation follows from its inputs
    inputs: list[int] = []  # numbers of the claims it follows from
    # Figures, units and dates that none of its passages has, and working that does not add up.
    # What one passage says differently is in `Evidence.warnings`; show both.
    warnings: list[str] = []
    deliverable_ids: list[str] = []
    evidence: list[Evidence] = []


class ConflictPosition(Contract):
    """What one side of a disagreement says."""

    value: str
    source_id: str | None = None
    deliverable_id: str | None = None
    note: str = ""  # date, authority, definition or scope that may explain the difference


class Conflict(Contract):
    id: str
    summary: str
    effect: str = ""  # how it affects the conclusion
    claim_ids: list[str] = []
    source_ids: list[str] = []
    positions: list[ConflictPosition] = []
    resolved: bool = False
    resolution: str = ""


# --- Checks -------------------------------------------------------------------


class Proof(Contract):
    """Something a person can open to see why a check has its status."""

    label: str
    kind: str  # "text" | "page" | "table" | "log" | "link"
    content: str = ""
    deliverable_id: str | None = None
    version: int | None = None
    page: int | None = None


class Check(Contract):
    id: str
    name: str
    description: str = ""
    method: CheckMethod
    status: CheckStatus
    required: bool = True
    clause_id: str | None = None
    deliverable_id: str | None = None
    version: int | None = None
    summary: str = ""
    proofs: list[Proof] = []
    ran_at: Timestamp | None = None
    attempts: int = 0  # more than one means the work was repaired and checked again
    waived_by: str | None = None
    waived_reason: str | None = None
    reviewer: str = ""  # model that judged it, for reviews
    same_model_review: bool = False  # it judged work of the same model
    shows: str = ""  # what it proved about this result, in one sentence
    not_tried: list[str] = []  # what nobody tried


class Gap(Contract):
    """Why a job is not complete, in words a reader can act on."""

    text: str
    clause_id: str | None = None
    check_id: str | None = None
    resolution: str = ""  # what would close it


class Outcome(Contract):
    status: JobStatus
    headline: str
    summary: str = ""
    gaps: list[Gap] = []
    disclosures: list[str] = []  # waivers, irreversible effects, outstanding costs
    shown: list[str] = []  # what was proved, the most telling first
    not_tried: list[str] = []
    decided_at: Timestamp


# --- Actions --------------------------------------------------------------------


class Action(Contract):
    """An effect outside the workspace. Approval binds to `fingerprint`; what runs is these exact bytes."""

    id: str
    tool: str
    verb: Verb
    title: str
    destination: str
    destination_note: str = ""  # e.g. "outside your organisation"
    terms: str = ""
    payload: dict[str, Any]
    preview: str = ""  # exact content the recipient would see
    fingerprint: str
    status: ActionStatus
    reversible: bool = False
    reason: str = ""  # the agent's reason, shown as its own words
    exposure: list[str] = []  # e.g. "This job has read private files"
    proposed_at: Timestamp
    expires_at: Timestamp | None = None
    decided_by: str | None = None
    decided_at: Timestamp | None = None
    guidance: str = ""
    receipt: str = ""
    replaces_id: str | None = None  # an earlier version whose approval no longer counts
    changes: list["ActionChange"] = []  # how this differs from the one it replaces


class ActionChange(Contract):
    field: str  # for actions "content" | "destination" | "terms" | "attachments"
    before: str
    after: str


# --- Progress ---------------------------------------------------------------------


class Milestone(Contract):
    """An outcome reached, described as a result and never as activity."""

    id: str
    text: str
    at: Timestamp


class Decision(Contract):
    id: str
    text: str
    rationale: str
    by: str  # "agent" or a person's name
    at: Timestamp


class Strand(Contract):
    """An agent working on the job. The lead stays accountable for the combined result."""

    id: str
    role: StrandRole
    title: str
    assignment: str = ""
    model: str
    status: str  # "running" | "done" | "failed" | "stopped"
    steps: int = 0
    spent_usd: Money
    activity: str = ""  # present-tense line about the current step
    result: str = ""


class Command(Contract):
    id: str
    kind: CommandKind
    timing: CommandTiming
    text: str = ""
    clause_id: str | None = None
    deliverable_id: str | None = None
    passage: str = ""
    status: CommandStatus
    by: str
    at: Timestamp
    applied_at: Timestamp | None = None
    applied_at_step: int | None = None
    materials: list[str] = []  # letters of what came with it
    places: list[Place] = []


class Stall(Contract):
    """Shown as its own state: the job is running but is learning nothing new."""

    since: Timestamp
    steps: int
    obstacle: str
    response: str  # what the engine is doing about it


# --- Spending -----------------------------------------------------------------------


class SpendEntry(Contract):
    id: str
    purpose: SpendPurpose
    model: str
    strand_id: str | None = None
    reserved_usd: Money
    actual_usd: Money | None
    basis: CostBasis
    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    provider: str = ""
    settled: bool
    at: Timestamp


class SpendSummary(Contract):
    spent_usd: Money
    reserved_usd: Money
    limit_usd: Money | None
    unknown_calls: int = 0  # calls whose cost no one reported
    calls: int = 0
    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    by_purpose: dict[SpendPurpose, Money] = {}


class TimeSummary(Contract):
    working_seconds: int
    waiting_seconds: int
    working_limit_seconds: int | None
    deadline_at: Timestamp | None
    unlikely_to_fit: str | None = None  # early warning, in words


# --- Views --------------------------------------------------------------------------


class LaneSegment(Contract):
    """One stretch of a job's history, taken from recorded events and never estimated."""

    state: LaneState
    start: Timestamp
    end: Timestamp | None = None  # None means until now


class JobCard(Contract):
    id: str
    title: str
    request: str  # shortened on a card, whole in the detail
    mode: JobMode
    phase: Phase
    status: JobStatus
    activity: str = ""
    headline: str = ""
    model: str
    requested_by: str
    created_at: Timestamp
    updated_at: Timestamp
    finished_at: Timestamp | None = None
    clauses_met: int = 0
    clauses_total: int = 0
    gaps: int = 0
    needs: int = 0  # open questions and approvals
    spent_usd: Money
    limit_usd: Money | None = None
    stalled: bool = False
    failed_checks: int = 0
    deadline_at: Timestamp | None = None
    lane: list[LaneSegment] = []  # filled for running jobs
    standing_id: str | None = None
    deliverable_kinds: list[DeliverableKind] = []


class JobDetail(JobCard):
    brief: Brief
    limits: EffectiveLimits
    questions: list[Question] = []
    deliverables: list[Deliverable] = []
    sources: list[Source] = []
    claims: list[Claim] = []
    conflicts: list[Conflict] = []
    facts: list[Fact] = []
    checks: list[Check] = []
    actions: list[Action] = []
    milestones: list[Milestone] = []
    decisions: list[Decision] = []
    strands: list[Strand] = []
    commands: list[Command] = []
    files: list[FileInfo] = []  # the same as `materials`, for programs that know only files
    materials: list[Material] = []
    spend: SpendSummary
    time: TimeSummary
    stall: Stall | None = None
    outcome: Outcome | None = None
    if_stopped_now: Outcome | None = None  # what the gate would decide at this moment
    verdict: "Verdict | None" = None
    lessons_used: list[str] = []
    review_model: str = ""  # judges the evidence and the result; the same as `model` if no other
    prompt_versions: dict[str, str] = {}
    viewers: list[str] = []
    approvers: list[str] = []


class Verdict(Contract):
    """The person's own judgement of a finished job: the independent outcome for calibration."""

    correct: bool
    note: str = ""
    by: str
    at: Timestamp


# --- Requests -------------------------------------------------------------------------

_LONGEST_SAID = 20_000  # characters


def _short_enough(text: str) -> str:
    if len(text) > _LONGEST_SAID:
        raise PydanticCustomError(
            "too_long",
            "This is too long for an instruction. Send it as a file and name it in materials.",
        )
    return text


Said = Annotated[str, AfterValidator(_short_enough)]
"""Words of a person that an agent has in view at every step."""


class JobCreate(Contract):
    request: str = Field(min_length=1, max_length=100_000)
    file_ids: list[str] = []
    materials: list[MaterialIn] = []  # instead of `file_ids`, with what each is for
    model: str | None = None  # "gateway_id/model_id"; None uses the default
    review_model: str | None = None
    limits: Limits | None = None
    viewers: list[str] = []  # ids of people; a job shows their names
    approvers: list[str] = []

    @model_validator(mode="after")
    def _files_are_named_once(self) -> Self:
        if self.file_ids and self.materials:
            raise PydanticCustomError(
                "named_twice", "Name the files in materials or in file_ids, not in both."
            )
        return self


class JobPeople(Contract):
    """Who else may see a job and who may approve its actions, by their ids."""

    viewers: list[str] = []
    approvers: list[str] = []


class CommandCreate(Contract):
    kind: CommandKind
    timing: CommandTiming = CommandTiming.AFTER_STEP
    text: Said = ""
    clause_id: str | None = None
    deliverable_id: str | None = None
    passage: str = Field(default="", max_length=20_000)
    materials: list[MaterialIn] = []
    places: list[Place] = Field(default=[], max_length=20)


class ModelChange(Contract):
    """None leaves that model as it is."""

    model: str | None = None
    review_model: str | None = None


class ClauseEdit(Contract):
    """Edit, confirm (an assumption becomes the person's own), add (no id in the path) or withdraw a clause."""

    text: str | None = None
    required: bool | None = None
    active: bool | None = None
    confirm: bool = False


class QuestionAnswer(Contract):
    answer: Said = Field(min_length=1)
    materials: list[MaterialIn] = []


class ActionDecision(Contract):
    approve: bool
    fingerprint: str  # must equal the action's current fingerprint
    guidance: str = Field(default="", max_length=20_000)


class CheckWaiver(Contract):
    reason: str = Field(min_length=3, max_length=2_000)


class PassageLock(Contract):
    """Wording that is there already and has to stay as it is."""

    text: str = Field(min_length=1, max_length=20_000)  # as the file has it, markers included


class VersionCreate(Contract):
    """A person's own edit of a text deliverable. Changed passages are locked by default."""

    text: str
    base_version: int
    note: str = ""
    lock_changes: bool = True


class VerdictCreate(Contract):
    correct: bool
    note: str = Field(default="", max_length=10_000)


class TraceEvent(Contract):
    seq: int
    job_id: str | None
    type: str
    actor: str
    at: Timestamp
    data: dict[str, Any]


class LiveEvent(Contract):
    """Something happening now that is not stored, such as text while it is being written.

    `data` replaces the previous one for the same job, kind and `strand_id`.
    """

    job_id: str
    kind: str
    data: dict[str, Any]
