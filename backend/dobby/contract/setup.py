"""Gateways, models, people, organisation policy, connections, learning and system health."""

from typing import Any

from pydantic import Field

from .base import Amount, Contract, Money, Timestamp
from .enums import MemoryKind, MemoryStatus, Permission, Profile, Provenance, Role, Verb
from .jobs import ActionChange, Limits


class GatewayPreset(Contract):
    key: str  # "openrouter", "agentrouter", "litellm", "ollama", ... "custom"
    name: str
    base_url: str
    needs_key: bool
    note: str = ""
    warning: str = ""
    suggested_model: str = ""  # its model to start with, as the gateway names it; empty if none


class Gateway(Contract):
    id: str
    name: str
    preset: str
    base_url: str
    key_hint: str = ""  # last four characters only
    headers: dict[str, str] = {}
    data_policy: str = ""  # what we ask of the gateway, in words
    no_training: bool = True
    zero_retention: bool = False
    status: str  # "untested" | "ok" | "error"
    status_detail: str = ""
    model_count: int = 0
    refreshed_at: Timestamp | None = None
    is_demo: bool = False


class GatewayWrite(Contract):
    name: str = Field(min_length=1, max_length=100)
    preset: str = "custom"
    base_url: str
    api_key: str | None = None  # write-only; None keeps the stored key
    headers: dict[str, str] = {}
    no_training: bool = True
    zero_retention: bool = False


class Capability(Contract):
    value: bool | None  # None means unknown
    provenance: Provenance
    said: bool | None = None  # by the gateway or a public list, kept when a test found otherwise
    said_by: Provenance = Provenance.UNKNOWN


class ModelInfo(Contract):
    ref: str  # "gateway_id/model_id"
    gateway_id: str
    gateway_name: str
    model_id: str
    name: str
    family: str = ""
    context_tokens: int | None = None
    max_output_tokens: int | None = None
    input_usd_per_million: Money | None = None
    output_usd_per_million: Money | None = None
    cached_usd_per_million: Money | None = None
    price_provenance: Provenance = Provenance.UNKNOWN
    tools: Capability
    structured_output: Capability
    vision: Capability
    reasoning: Capability
    parallel_tools: Capability
    profile: Profile
    wire: str  # "chat" | "responses"
    probed_at: Timestamp | None = None
    probe_notes: list[str] = []
    enabled: bool = True


class ModelEdit(Contract):
    input_usd_per_million: Amount | None = None
    output_usd_per_million: Amount | None = None
    cached_usd_per_million: Amount | None = None
    context_tokens: int | None = None
    profile: Profile | None = None
    wire: str | None = None
    enabled: bool | None = None


class Person(Contract):
    id: str
    name: str
    role: Role
    has_passcode: bool
    created_at: Timestamp


class PersonWrite(Contract):
    name: str = Field(min_length=1, max_length=100)
    role: Role
    passcode: str | None = Field(default=None, min_length=8, max_length=200)


class SignIn(Contract):
    name: str
    passcode: str = ""


class Session(Contract):
    person: Person | None
    needs_sign_in: bool


class OrganisationPolicy(Contract):
    """The outer bound. No person, job, document or lesson can widen it."""

    max_job_usd: Amount | None
    max_day_usd: Amount | None
    permissions: dict[Verb, Permission]
    allowed_domains: list[str] = []
    blocked_domains: list[str] = []
    allowed_models: list[str] = []
    require_no_training: bool = True
    job_retention_days: int | None = Field(default=None, ge=1, le=36_500)
    memory_retention_days: int | None = Field(default=None, ge=1, le=36_500)


class Settings(Contract):
    organisation: OrganisationPolicy
    defaults: Limits
    default_model: str | None = None
    review_model: str | None = None
    small_model: str | None = None  # triage, summaries; None uses the default model
    max_parallel_jobs: int = Field(default=3, ge=1, le=16)
    max_assistants: int = Field(default=3, ge=0, le=8)
    learn_from_jobs: bool = True
    timezone: str = "UTC"


class SearchProvider(Contract):
    key: str  # "searxng" | "tavily" | "exa" | "brave"
    configured: bool
    healthy: bool | None
    detail: str = ""


class Connection(Contract):
    """An MCP server. Its tools stay quarantined until a person accepts their exact definitions."""

    id: str
    name: str
    url: str
    status: str
    status_detail: str = ""
    tools: list["ConnectionTool"] = []


class ConnectionTool(Contract):
    name: str
    description: str
    verb: Verb
    accepted: bool
    changed: bool = False  # definition differs from the accepted one
    changes: list[ActionChange] = []  # how, by "description", "input_schema" or "annotations"
    definition_hash: str = ""  # of exactly what is shown here
    input_schema: dict[str, Any] = {}
    claims: str = ""  # what the server says about its effects, which nobody has verified


class ConnectionWrite(Contract):
    name: str = Field(min_length=1, max_length=60)
    url: str
    token: str | None = None


class ConnectionToolEdit(Contract):
    accepted: bool | None = None
    verb: Verb | None = None
    definition_hash: str | None = None  # needed to accept: the definition the person was shown


class Health(Contract):
    """The API's own condition, for health checks. Readable without signing in."""

    ok: bool
    version: str
    detail: str = ""


class SystemPart(Contract):
    name: str
    ok: bool
    detail: str = ""


class SystemStatus(Contract):
    version: str
    parts: list[SystemPart]
    isolation: str  # "container" | "container+landlock" | "unknown"
    isolation_detail: str
    search: list[SearchProvider]
    email_ready: bool = False


# --- Learning ---------------------------------------------------------------------------


class Memory(Contract):
    id: str
    kind: MemoryKind
    status: MemoryStatus
    text: str
    applies_to: str = ""  # when to use it
    origin: str  # "person" | "job"
    job_id: str | None = None
    uses: int = 0
    helped: int = 0
    evidence: str = ""  # what happened that taught this
    trial: "Trial | None" = None
    expires_at: Timestamp | None = None
    created_at: Timestamp
    updated_at: Timestamp


class MemoryWrite(Contract):
    kind: MemoryKind = MemoryKind.PREFERENCE
    text: str = Field(min_length=1, max_length=4_000)
    applies_to: str = ""
    status: MemoryStatus | None = None
    expires_at: Timestamp | None = None


class MemoryVersion(Contract):
    """How a memory read before, so that a change can be undone."""

    version: int
    status: MemoryStatus
    text: str
    applies_to: str = ""
    author: str
    created_at: Timestamp


class MemoryRevert(Contract):
    version: int


class Trial(Contract):
    """A paired comparison on unfamiliar tasks at equal budgets."""

    id: str
    subject: str  # memory id or "prompt:<name>@<version>"
    status: str  # "running" | "done" | "failed"
    cases: int = 0
    better: int = 0
    worse: int = 0
    same: int = 0
    baseline_cost_usd: Money
    candidate_cost_usd: Money
    conclusion: str = ""  # "better" | "worse" | "insufficient evidence"
    explanation: str = ""
    model: str = ""
    at: Timestamp


class PromptVersion(Contract):
    name: str
    version: str
    active: bool
    origin: str  # "shipped" | "optimised" | "person"
    text: str
    score: float | None = None
    baseline_score: float | None = None
    cases: int = 0
    note: str = ""
    model: str = ""  # empty applies to every model
    created_at: Timestamp


class PromptActivate(Contract):
    """Naming the shipped version goes back to it."""

    version: str
    model: str = ""  # empty applies to every model


class Rate(Contract):
    label: str
    successes: int
    total: int
    low: float | None = None  # Wilson interval; None when there is too little evidence
    high: float | None = None
    enough: bool


class LearningReport(Contract):
    checked_jobs: int
    verified_completion: list[Rate]  # by model and kind of work
    confident_errors: int  # marked complete, later judged wrong
    needless_refusals: int  # ended blocked, later judged possible
    cost_per_verified_usd: Money | None = None
    median_minutes: float | None = None
    interruptions_per_job: float | None = None
    approval_rate: float | None = None
    improver: list[Rate] = []  # how often each version's proposals proved better
    notes: list[str] = []
