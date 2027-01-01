"""Jobs: the brief, limits, deliverables, evidence, checks, approvals and spending."""

from typing import TYPE_CHECKING, Annotated, Any, Literal, Self

from pydantic import AfterValidator, ConfigDict, Field, model_validator
from pydantic_core import PydanticCustomError

from .base import Amount, Contract, Money, Timestamp
from .choices import Choice
from .digest import Digest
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
    Effect,
    EndedBy,
    JobMode,
    JobStatus,
    Located,
    Permission,
    Phase,
    SourceKind,
    SourceMode,
    SpendPurpose,
    Standing,
    StrandRole,
    Support,
    Used,
    Verb,
)
from .material import FileInfo, Material, MaterialIn, Place, SheetPreview

if TYPE_CHECKING:
    from .rounds import Round  # which completes `JobDetail`, because it needs what is here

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


class SaidLater(Contract):
    """Words of a person that change a line. The line keeps its text; these count more."""

    command_id: str
    words: str
    suggestion: str = ""  # how the line could read now; nothing rests on it


class Clause(Contract):
    id: str
    number: int
    text: str
    origin: ClauseOrigin
    required: bool = True
    active: bool = True
    how_checked: str = ""
    deliverable_ids: list[str] = []
    words: str = ""  # those of the person that it was read from
    command_id: str | None = None  # the instruction they are in; None: the request
    round: int = 1
    changed_by: list[SaidLater] = []
    # Of an assumed line: what a wrong guess would change, and what the guess rests on.
    changes: Effect | None = None
    why: str = ""
    kept_by: str = ""  # of a kept sentence: whose it is. Empty for one that is everybody's


class Brief(Contract):
    version: int = 0
    purpose: str = ""
    audience: str = ""
    success: str = ""
    clauses: list[Clause] = []


class Question(Contract):
    """An open point: something nobody had said. Without an assumption, the job waits for it."""

    id: str
    number: int  # never changes: "p2"
    text: str
    why: str  # what the guess rests on, and from which value on a wrong one would matter
    options: list[str] = []
    assumption: str = ""  # what the work goes on with
    changes: Effect  # what a wrong guess would change
    clause_id: str | None = None  # the line of the brief it is about
    asked: bool  # False: only noted, because a wrong guess matters little or enough is open
    answer: str | None = None
    agreed: bool = False  # the answer was a yes to the assumption
    asked_at: Timestamp
    answered_at: Timestamp | None = None


class Guess(Contract):
    """An assumption that still holds only because nobody has said otherwise."""

    ref: str  # "line 5" | "p2" | "B", as claims name it
    text: str
    why: str = ""
    changes: Effect
    question_id: str | None = None
    clause_id: str | None = None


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
    same_as: str | None = None  # another form of that deliverable, such as a picture as SVG
    used: Used = Used.HERE
    beside: str = ""  # what whoever asked has to know and the file cannot say; empty for most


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
    guesses: list[str] = []  # and `Guess.ref` of the assumptions it rests on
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
    settled_by: str = ""  # "agent" or a person's name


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
    accepted_in: int | None = None  # a person accepted this gap in that round, and it failed again
    accepted_finding: str = ""  # what it said then
    objection: str = ""  # why the agent left the work as it is, in its own words
    judged_again: bool = False  # the same work was judged once more, without that reason
    was: CheckStatus | None = None  # of a stale one: how it ended before the work changed


class Gap(Contract):
    """Why a job is not complete. `text` and `to_do` are what a person reads who decides about it,
    a plain sentence each; `finding` and `resolution` are exact, for *Why* and for a model."""

    text: str  # what is wrong in the result
    to_do: str = ""  # what the person can do
    finding: str = ""  # what was found, with the name of the check
    clause_id: str | None = None
    check_id: str | None = None
    also: list[str] = []  # other checks that the same missing package left open
    resolution: str = ""  # what would close it, after "Closes when"


class Outcome(Contract):
    status: JobStatus
    headline: str
    ended_by: EndedBy = EndedBy.HANDED_IN
    summary: str = ""
    gaps: list[Gap] = []
    guesses: list[Guess] = []  # that the result rests on, the heaviest first
    sent: list[str] = []  # ids of the actions that have happened
    disclosures: list[str] = []  # waivers, irreversible effects, outstanding costs
    said: str = ""  # what the agent said to it when it handed it in, such as the cause of a fault
    shown: list[str] = []  # what was proved, the most telling first
    not_tried: list[str] = []  # what nobody tried, particular to this result
    usual: list[str] = []  # what holds for every result of this kind, or made with these models
    digest: Digest = Digest()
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
    status: str  # "waiting" | "running" | "done" | "failed" | "stopped"
    steps: int = 0
    spent_usd: Money
    activity: str = ""  # present-tense line about the current step
    result: str = ""
    round: int = 1
    # What it was given by number, and the numbers of the claims it has recorded.
    lines: list[int] = []
    sources: list[str] = []
    facts: list[str] = []
    claims: list[int] = []


class ReadBy(Contract):
    """An agent that has answered with an instruction before it."""

    strand_id: str
    name: str
    step: int


class Command(Contract):
    id: str
    number: int  # never changes: "i12"
    kind: CommandKind
    timing: CommandTiming
    text: str = ""
    put_together: bool = False  # Dobby wrote the text when somebody pressed "Go on"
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
    round: int = 1
    strand_id: str | None = None  # the one agent it is meant for; None: whom it concerns
    standing: Standing = Standing.IN_FORCE
    lines: list[int] = []  # of the brief, that were read from it or that it changes
    read_by: list[ReadBy] = []
    handed_back: list[str] = []  # names of agents that ended before they read it
    releases: list[str] = []  # ids of fixed passages it allows to change


class Stall(Contract):
    """Shown as its own state: the job is running but is learning nothing new."""

    since: Timestamp
    steps: int
    obstacle: str
    response: str  # what the engine is doing about it


class Away(Contract):
    """What the job needs did not answer, or something broke. It tries again by itself."""

    model_config = ConfigDict(serialize_by_alias=True)

    what: Literal["model", "sandbox", ""] = Field(alias="with")  # "" when it is neither, or both
    since: Timestamp
    tries_again_at: Timestamp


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
    round_usd: Money  # spent in the present round
    limit_usd: Money | None  # of a round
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
    round_working_seconds: int = 0


# --- Views --------------------------------------------------------------------------


class WhyRest(Contract):
    """One thing that something rests on, in the exact words."""

    text: str
    source_id: str | None = None
    evidence_id: str | None = None
    ref: str = ""  # what `GET /jobs/{id}/why/{ref}` says more about
    guess: bool = False  # nobody has confirmed it


class Why(Contract):
    """Why something is so, from the records and never from a model."""

    title: str
    by: str
    at: Timestamp | None = None
    event_seq: int | None = None  # that moment in the record
    rests_on: list[WhyRest] = []
    checked: str  # what was checked, by whom and with what result, or "No"
    if_wrong: str = ""  # empty when nobody recorded it
    open_ref: str = ""  # what *Open* leads to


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
    needs: int = 0  # questions put to a person and approvals
    # Of a job that ended, for the line that its page has under the title: `StillToDo.names` of
    # what is wrong or unfinished, and of what nobody has checked.
    not_ready: list[str] = []
    not_checked: list[str] = []
    spent_usd: Money
    limit_usd: Money | None = None
    failed_checks: int = 0
    deadline_at: Timestamp | None = None
    unread: bool = False  # it ended after this person last saw their desk
    nothing_new_since: Timestamp | None = None  # it runs, and learns nothing
    standing_id: str | None = None
    deliverable_kinds: list[DeliverableKind] = []
    round: int = 1


class JobDetail(JobCard):
    brief: Brief
    limits: EffectiveLimits
    questions: list[Question] = []
    guesses: list[Guess] = []  # every assumption still open, the heaviest first
    may_answer: list[str] = []  # names of those who may, when the reader may not
    deliverables: list[Deliverable] = []
    sources: list[Source] = []
    claims: list[Claim] = []
    conflicts: list[Conflict] = []
    facts: list[Fact] = []
    choices: list[Choice] = []  # which the person can weigh in another way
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
    away: Away | None = None  # only while it stands in the queue because of that
    outcome: Outcome | None = None
    if_stopped_now: Outcome | None = None  # what the gate would decide at this moment
    news: str | None = None  # what a run found that the one before did not; None: not recorded
    verdict: "Verdict | None" = None
    kept_used: list["KeptUsed"] = []
    suggestion: "Suggestion | None" = None  # only for whoever asked for the job
    review_model: str = ""  # judges the evidence and the result; the same as `model` if no other
    prompt_versions: dict[str, str] = {}
    viewers: list[str] = []
    approvers: list[str] = []
    rounds: list["Round"] = []
    said_share: float = 0  # what binds the agents, as a share of what the model can read


class KeptUsed(Contract):
    """A kept sentence that the work goes by without being a line of the brief: a way of working,
    or anything that goes for a short answer."""

    id: str
    text: str  # as it read then
    by: str = ""  # whose it is. Empty for one that is everybody's


class Suggestion(Contract):
    """What Dobby would keep from this job for later ones. It is used only after a yes."""

    text: str
    words: str  # what happened here that led to it, word for word
    earlier_job_id: str | None = None  # where the same had happened before
    earlier_title: str = ""


class SuggestionAnswer(Contract):
    keep: bool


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
    strand_id: str | None = None  # only with `steer`: the one agent it is for
    # Only with `revise`: the terms of the new round.
    limits: Limits | None = None
    model: str | None = None
    review_model: str | None = None
    from_round: int | None = None  # start from the state of that round; the text may be empty then
    keep: str = "now"  # only with `cancel`: "now" | "earlier", which result stays
    releases: list[str] = []  # ids of fixed passages that this may change


class CommandEdit(Contract):
    """What became of an instruction. None leaves it as it is."""

    withdrawn: bool | None = None
    covered: bool | None = None  # the brief says it


class ModelChange(Contract):
    """None leaves that model as it is."""

    model: str | None = None
    review_model: str | None = None


class ClauseEdit(Contract):
    """Edit, confirm (say yes to an assumption), add (no id in the path) or withdraw a clause."""

    text: str | None = None
    required: bool | None = None
    active: bool | None = None
    confirm: bool = False
    unchanged_by: str | None = None  # id of an instruction that does not concern this line


class QuestionAnswer(Contract):
    answer: Said = Field(min_length=1)
    for_later_runs: bool = False  # of the same standing work
    materials: list[MaterialIn] = []


class AskAnswer(Contract):
    """An answer to an `Ask`: one of the ready ones, or words and files."""

    answer: int | None = Field(default=None, ge=0)  # index in `Ask.answers`
    words: Said = ""
    materials: list[MaterialIn] = []
    for_later_runs: bool = False  # of the same standing work

    @model_validator(mode="after")
    def _says_something(self) -> Self:
        if self.answer is None and not self.words.strip() and not self.materials:
            raise PydanticCustomError(
                "no_answer", "Choose an answer, write one, or hand over a file."
            )
        return self


class RoundCreate(Contract):
    """Starts the round that makes what was decided and what Dobby still has to do."""

    limits: Limits | None = None  # None: as the round before


class ActionDecision(Contract):
    approve: bool
    fingerprint: str  # must equal the action's current fingerprint
    guidance: str = Field(default="", max_length=20_000)


class CheckWaiver(Contract):
    reason: str = Field(min_length=3, max_length=2_000)
    also: list[str] = Field(default=[], max_length=50)  # `Gap.also`: accepted with it, or none is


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
