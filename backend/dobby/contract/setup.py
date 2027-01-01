"""Gateways, models, people, organisation policy, connections, learning and system health."""

from datetime import date
from enum import StrEnum
from typing import Any

from pydantic import Field, SecretStr

from .base import Amount, Contract, Money, Timestamp
from .enums import DeliverableKind, KeptAbout, Permission, Profile, Provenance, Role, Verb
from .jobs import ActionChange, Limits


class SignInMethod(StrEnum):
    """How Dobby shows a gateway who is calling."""

    NONE = "none"
    KEY = "key"
    AWS = "aws"  # an IAM access key, with which every request is signed
    GOOGLE = "google"  # a service account, exchanged for tokens
    ENTRA = "entra"  # Microsoft Entra ID, which gives tokens
    OAUTH = "oauth"  # another OAuth 2.0 server that gives tokens for client credentials


class EntraCloud(StrEnum):
    PUBLIC = "public"
    US_GOVERNMENT = "us_government"
    CHINA = "china"


class PresetField(Contract):
    """A part of a preset's address that the person fills in, sent back in `GatewayWrite.place`."""

    name: str  # "region", "project", "location"
    label: str
    example: str
    default: str = ""
    required: bool = True


class GatewayPreset(Contract):
    key: str  # "openrouter", "anthropic", "azure", "bedrock", "litellm", "ollama", ... "custom"
    name: str
    base_url: str  # with {names} of `fields` in it, or empty when the person has to enter it
    address_example: str = ""  # what an address looks like, where the person enters it
    needs_key: bool
    sign_ins: list[SignInMethod] = []  # what it accepts, the usual one first
    fields: list[PresetField] = []
    lists_models: bool = True  # False: the person adds models by name
    privacy: str = ""  # what the provider's terms say about training and retention, with a date
    note: str = ""
    warning: str = ""
    suggested_model: str = ""  # its model to start with, as the gateway names it; empty if none
    asked_each_time: bool = False  # every request asks for providers that do not train on the data
    on_own_machine: bool = False  # nothing leaves the person's own machines


class Gateway(Contract):
    id: str
    name: str
    preset: str
    base_url: str
    key_hint: str = ""  # last four characters only
    headers: dict[str, str] = {}
    data_policy: str = ""  # what we ask of the gateway, in words
    no_training: bool = True
    keeps_from_training: bool = True  # stated by a person, or asked of it with every request
    zero_retention: bool = False
    secret_headers: list[str] = []  # names only
    sign_in: "GatewaySignIn"
    tested: str = ""  # the last test in one or two sentences, step by step; empty unless it is ok
    status: str  # "untested" | "ok" | "error"
    status_detail: str = ""
    model_count: int = 0
    refreshed_at: Timestamp | None = None
    is_demo: bool = False


class GatewaySignIn(Contract):
    """How a gateway is signed in to, without any secret. Fields of other methods are empty."""

    method: SignInMethod
    access_key_id: str = ""  # AWS
    region: str = ""  # AWS
    account: str = ""  # Google: the address of the service account
    cloud: EntraCloud | None = None
    tenant_id: str = ""
    token_url: str = ""  # another OAuth server
    client_id: str = ""
    scope: str = ""
    audience: str = ""  # another OAuth server; a few insist on it
    uses_certificate: bool = False
    secret_ends_on: date | None = None  # as entered by the person
    warning: str = ""  # that the secret ends soon, or has ended
    renews: bool = False  # tokens are fetched and renewed by Dobby
    renewed_at: Timestamp | None = None  # the last attempt to get a token, by any process
    renewal_works: bool | None = None  # None: not tried yet
    valid_minutes: int | None = None  # how long that token was valid when it came
    detail: str = ""  # why the last renewal failed


class GatewaySignInWrite(Contract):
    """Only the fields of its method are read. A secret that is None keeps the stored one."""

    method: SignInMethod
    access_key_id: str = ""
    secret_access_key: str | None = None
    session_token: str | None = None  # with temporary AWS keys, which begin with ASIA
    region: str = ""  # only when the address does not name it
    service_account: str | None = None  # the text of the JSON file
    cloud: EntraCloud = EntraCloud.PUBLIC
    tenant_id: str = ""
    token_url: str = ""
    client_id: str = ""
    client_secret: str | None = None
    certificate: str | None = None  # PEM: the private key and the certificate, instead of a secret
    scope: str = ""
    audience: str = ""
    secret_ends_on: date | None = None


class GatewayWrite(Contract):
    name: str = Field(min_length=1, max_length=100)
    preset: str = "custom"
    base_url: str = ""  # empty: the preset's own, completed with `place`
    place: dict[str, str] = {}  # values for the preset's `fields`
    api_key: str | None = None  # write-only; None keeps the stored key
    sign_in: GatewaySignInWrite | None = None  # None: as before, or the key above
    headers: dict[str, str] = {}
    secret_headers: dict[str, str | None] | None = None  # None keeps all, or the one it is for
    no_training: bool = True
    zero_retention: bool = False


class PastedSecret(Contract):
    text: SecretStr = Field(max_length=20_000)


class SecretGuess(Contract):
    """What a pasted text seems to be, judged by its form alone. Nobody was asked."""

    preset: str | None = None  # None: not sure whose it is
    method: SignInMethod | None = None
    kind: str  # in words, such as "an Anthropic API key"
    needs: list[str] = []  # fields still missing, by their names in the write contracts; one that
    # was just pasted stands here when it cannot be used
    found: dict[str, str] = {}  # what it says that is no secret, such as project or access_key_id
    message: str
    warning: str = ""


class Capability(Contract):
    value: bool | None  # None means unknown
    provenance: Provenance
    said: bool | None = None  # by the gateway or a public list, kept when a test found otherwise
    said_by: Provenance = Provenance.UNKNOWN
    note: str = ""  # for one learned in use: the refusal that taught it


class ModelInfo(Contract):
    ref: str  # "gateway_id/model_id"
    gateway_id: str
    gateway_name: str
    model_id: str
    name: str
    family: str = ""
    context_tokens: int | None = None
    working_tokens: int | None = None  # how much of it is filled at most; None: Dobby decides
    max_output_tokens: int | None = None
    input_usd_per_million: Money | None = None
    output_usd_per_million: Money | None = None
    cached_usd_per_million: Money | None = None
    price_provenance: Provenance = Provenance.UNKNOWN
    context_provenance: Provenance = Provenance.UNKNOWN
    tools: Capability
    structured_output: Capability
    vision: Capability
    reasoning: Capability
    parallel_tools: Capability
    profile: Profile
    profile_provenance: Provenance = Provenance.UNKNOWN  # unknown: worked out from the rest
    # Whether it is trusted with pages and drawings, or only with words, tables and files from data.
    makes_pages: bool = False
    makes_pages_provenance: Provenance = Provenance.UNKNOWN  # unknown: worked out from the rest
    wire: str  # "chat" | "responses" | "messages"
    wire_provenance: Provenance = Provenance.UNKNOWN  # unknown: what most gateways understand
    probed_at: Timestamp | None = None
    probe_notes: list[str] = []
    enabled: bool = True


class ModelEdit(Contract):
    input_usd_per_million: Amount | None = None
    output_usd_per_million: Amount | None = None
    cached_usd_per_million: Amount | None = None
    context_tokens: int | None = None
    working_tokens: int | None = Field(default=None, ge=1, le=100_000_000)
    profile: Profile | None = None
    makes_pages: bool | None = None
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
    """The outer bound. No person, job, document or kept sentence can widen it."""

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
    # What is weaker than it could be, or not known yet, for a person. Empty when nothing is wrong,
    # and when the sandbox does not answer, which its part says.
    isolation_problem: str = ""
    search: list[SearchProvider]
    email_ready: bool = False


# --- Learning ---------------------------------------------------------------------------


LONGEST_KEPT = 200  # characters: one sentence


class Kept(Contract):
    """A sentence that Dobby goes by in later jobs. Advice: it changes no limit, permission or
    check, and what is said in a job counts more."""

    id: str
    text: str
    about: KeptAbout
    kinds: list[DeliverableKind] = []  # only for this kind of work. Empty: for any
    yours: bool = False  # the reader's own. Neither this nor `everybody`: offered by somebody else
    everybody: bool = False
    offered: bool = False  # for everybody's jobs. An owner decides, after a trial
    by: str  # who wrote it or said yes to it
    version: int = 1
    suggested: bool = False  # Dobby worded it from what happened in the job
    job_id: str | None = None
    job_title: str = ""
    evidence: str = ""  # the words of that job which led to it
    trial: "Trial | None" = None  # of these words
    last_used_at: Timestamp | None = None
    created_at: Timestamp


class KeptWrite(Contract):
    text: str = Field(max_length=LONGEST_KEPT)
    about: KeptAbout = KeptAbout.RESULT
    kinds: list[DeliverableKind] = []
    job_id: str | None = None  # the job beside which it was written


class KeptVersion(Contract):
    """How a sentence read before, so that a change can be undone."""

    version: int
    text: str
    about: KeptAbout
    kinds: list[DeliverableKind] = []
    author: str
    created_at: Timestamp


class KeptRevert(Contract):
    version: int


class Trial(Contract):
    """A paired comparison on unfamiliar tasks at equal budgets."""

    id: str
    subject: str  # id of a kept sentence or "prompt:<name>@<version>"
    status: str  # "running" | "done" | "failed"
    planned: int = 0  # cases in the whole trial; 0 when nobody recorded it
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
    """What it is a rate of: all work, one model, one kind of work or one version of a prompt."""

    label: str
    model: str = ""
    deliverable_kind: str = ""  # with a model: its work of this kind only
    version: str = ""  # of the prompt that suggested them
    on: str = ""  # with a version: what it was tried on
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
