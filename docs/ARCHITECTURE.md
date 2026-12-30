# Architecture

Dobby takes a request, agrees what a good result is, does the work inside limits the person controls, and proves the result before calling it complete. This document is the agreement between the parts. The product requirements are in [SPEC.md](SPEC.md).

## Principles

1. **The server decides what is true.** Models propose; code records. Completion, permission, spending, coverage and provenance are computed from records and never read from model prose.
2. **Events first.** `events` is append-only and ordered. Every state change writes its event in the same transaction as its table rows.
3. **One gate for each promise.** All model calls go through `budget`. All outside effects go through `actions`. All fetching goes through `sources.fetch`. All completions go through `checks.gate`.
4. **Gates do not depend on the model.** A weaker model gets more scaffolding (`guided` profile), never looser checks.
5. **Say what is not known.** "Found nothing", "could not look" and "not checked" are three different results everywhere.

## Services

| Service | Role | Networks | Published |
|---|---|---|---|
| `web` | Caddy: static React app, proxies `/api` | edge | `127.0.0.1:${DOBBY_PORT:-8080}` |
| `api` | FastAPI: queries, commands, one SSE stream | edge, data, egress | no |
| `worker` | Same image as `api`. Engine, scheduler, tools. **No listening port.** | data, egress, sandbox | no |
| `db` | Postgres 19, volume mounted at `/var/lib/postgresql` | data | no |
| `sandbox` | Code execution, LibreOffice, Chromium. No secrets, no internet | sandbox (internal, gateway isolated) | no |
| `searxng` | Keyless web search | data, egress | no |
| `evals` | Same code as `api`, with the prompt cases and the optimiser. Runs one command and ends; compose profile `evals` | data, egress | no |
| `mock-gateway` | Scripted OpenAI-compatible gateway with a small invented web, which is searched while the default model is one of its own; compose profile `demo` | data | no |

Volumes: `database`, `blobs` (content-addressed files, api + worker), `keys` (master key, api + worker), `workspaces` (sandbox only), `sandbox-token` (the token the sandbox makes when it first starts; the worker reads it) and `eval-results` (evals only). A backup is `database`, `blobs` and `keys`: see [OPERATIONS.md](OPERATIONS.md). The sandbox can reach nothing but whatever joins its network, and the worker does not listen there.

## Backend packages (`backend/dobby/`)

Four groups. A package imports from its own group and from those below it, never from one above. In the second group the packages use each other, and no two modules import each other.

```
api/            routers only: validate, call a service, return contract models
engine/         supervisor, loop, phases, context, stall, inbox, strands; `worker.py` starts it

jobs/           creating, steering, sharing and deleting jobs; the desk
standing/       schedules, triggers, comparing runs     learning/  memory, trials, prompt versions, report
tools/          what the model can call                 checks/    registry, runners, completion gate
deliverables/   versions, rendering, export, facts      evidence/  claims, matching, guards, support review
actions/        ledger, policy, executors               connections/  MCP
gateway/        model client, adapters, registry        budget/    ledger

system/         heartbeat, what the Health page shows   sandbox/   client for the sandbox service
prompts/        text + registry (see Prompts)           sources/   fetch, search, extraction, intake, material
organisation/   people, sessions, access, settings

store/          tables, sessions, events, blobs         core/      config, ids, clock, crypto, errors
contract/       public models (the web app's types are generated from these)
```

### Interfaces the parts rely on

Services are plain classes built once in `dobby/services.py` (`Services` dataclass; one constructor `build_services(settings) -> Services`, used by both processes and by tests with fakes). Every service takes its collaborators in its constructor. All I/O is async.

```python
# store
class Database:  # store/session.py
    def session(self) -> AsyncContextManager[AsyncSession]        # transaction; commits on success
class EventLog:  # store/events.py
    async def append(self, s: AsyncSession, job_id: str | None, type: str, data: dict, actor: str = "engine") -> int   # keep that transaction short
    async def read(self, after: int = 0, *, job_id: str | None = None, limit: int = 500) -> list[TraceEvent]
    def follow(self, after: int) -> AsyncIterator[TraceEvent]     # replay, then LISTEN/NOTIFY; never misses, never repeats
    async def live(self, job_id: str, kind: str, data: dict) -> None   # ephemeral, throttled, not stored (text being drafted);
                                                                       # data is a snapshot that replaces the previous one
class Blobs:     # store/blobs.py
    async def put(self, data: bytes) -> str                       # sha256
    async def get(self, sha: str) -> bytes
class Pairing:   # store/pairing.py
    async def problem(self, s: AsyncSession) -> str               # why no stored file may be deleted; empty when they are this database's

# gateway
@dataclass(frozen=True) class ToolCall:  id: str; name: str; arguments: dict; error: str | None
@dataclass(frozen=True) class ModelTurn: text: str; tool_calls: list[ToolCall]; raw: dict; finish: Finish; usage: Usage; model: str; provider: str; reasoning: str; notes: tuple[str, ...]
class ModelClient:  # gateway/client.py - the only way to call a model
    async def complete(self, call: ModelCall, on_text: OnText | None = None, on_call: OnCall | None = None) -> ModelTurn   # both receive all of it so far
    async def structured(self, call: ModelCall, schema: type[T]) -> T   # strict schema -> loose -> forced tool -> JSON mode -> prompted; one repair
@dataclass class ModelCall: model_ref: str; messages: list[dict]; purpose: SpendPurpose; system: str; tools: list[ToolSpec]; tool_choice: str; parallel_tools: bool; job_id: str | None; strand_id: str | None; run_id: str; max_output: int | None; reasoning_effort: str | None; temperature: float | None

# budget
class Budget:
    async def reserve(self, call: ModelCall, estimate: Estimate, *, retry=False) -> Reservation    # atomic; raises BudgetExceeded / PriceUnknown
    async def settle(self, r: Reservation, usage: Usage) -> None
    async def release(self, r: Reservation) -> None
    async def summary(self, job_id: str) -> SpendSummary

# actions
class Actions:
    async def propose(self, job_id, tool, request, *, reason="", terms="", strand_id=None, replaces_id=None, action_id=None, epoch=None) -> Action
                                                                  # verb, destination, title and preview come from the executor
    async def decide(self, action_id, decision: ActionDecision, person: Person) -> Action
    async def run(self, action_id) -> Action                      # re-checks policy, consumes approval, executes stored bytes
    async def reconcile(self, job_id) -> list[Action]             # executing after a crash -> unknown
    async def resolve(self, action_id, happened, note, person) -> Action               # a person settles an unknown
    async def reconsider(self, job_id) -> list[Action]            # after the limits changed
    async def void_open(self, job_id, reason) -> list[Action]     # when the job ends
    async def ready(self, job_id) -> list[str]                    # approved, to be run by the job's worker
    async def expire(self) -> int                                 # housekeeping
    def reply(self, action) -> str                                # what the agent is told; starts with the status
class Policy:
    async def effective(self, job_id) -> EffectiveLimits          # organisation ∩ (job, or the default) ∩ lines of the brief, with sources
    async def permission(self, job_id, verb, destination) -> Permission

# sources
class Fetcher:  async def get(self, url, *, limits: EffectiveLimits) -> Fetched   # SSRF-safe, pinned IP, manual redirects
class Search:   async def search(self, query, *, limits, count=8) -> SearchResult  # .status: "ok" | "empty" | "failed", .errors
class Sources:  async def add(...) -> Source;  async def text(self, source_id) -> str
class Files:    async def intake(self, name, data, uploaded_by=None) -> FileInfo                    # extract text; tables; scans flagged
class Materials:  # sources/materials.py: what people hand over to a job
    async def add(self, session, job, wanted: Sequence[MaterialIn], person, *, command_id=None) -> list[str]   # letters; in the caller's transaction
    async def add_to_job(self, job_id, wanted, person) -> list[Material]
    async def change(self, job_id, letter, wanted: MaterialChange, person) -> Material
    async def of_job(self, job_id) -> list[Material]              # also what was replaced, not what was removed
async def items_of(session, job_id, *, also_replaced=False) -> list[Item]   # sources/material_rows.py: for tools, checks and the engine
def named(items, wanted) -> tuple[Item, str] | None               # "B", "contract (2).docx", "B/src/app.py" -> item, path inside it
# core
class LimitedProcess: async def run(self, module, request: bytes) -> bytes | None   # core/limited.py: a parser with limits on time and memory

# evidence
class Evidences: async def claim(self, job_id, text, kind, quotes: Sequence[QuoteIn] = (), working="", *, inputs=(), strand_id=None) -> Claim
                 async def review(self, job_id, model_ref) -> ReviewResult        # support judgements, then the sceptic pass
# deliverables
class Deliverables: async def write(self, job_id, deliverable_id, data: bytes, author, note, base_version=None, filename="") -> DeliverableVersion
                    async def add(self, s, job_id, kind, title, filename="", *, base_file_id=None, look_file_id=None, repairs=False, covers_file_ids=()) -> DeliverableRow
                    async def promise(self, job_id, deliverable_id, *, base_file_id=None, look_file_id=None) -> None   # what only turns out later
                    async def render(self, deliverable_id, version) -> int         # page PNGs via sandbox; returns count
                    async def export(self, deliverable_id, version, fmt) -> ExportedFile   # citations survive as numbered notes
# checks
class Checks: async def plan(self, job_id) -> list[Check]
              async def run(self, job_id, *, patient=False) -> list[Check]         # patient: raises Unavailable when something a check needs was down
              async def list(self, job_id) -> list[Check]                          # a result that something has overtaken shows as stale
              async def waive(self, job_id, check_id, reason, person) -> Check     # holds only while the work stays as it is
              async def rerun(self, job_id, check_id, person) -> Check             # sends a finished job back to its check phase
class Gate:   async def decide(self, job_id, *, epoch=None, ended_by=HANDED_IN) -> Outcome   # the only writer of final statuses
              async def preview(self, job_id) -> Outcome                           # what `decide` would say now; writes nothing
              async def cancel(self, job_id, *, by) -> Outcome
              async def reconsider(self, job_id) -> Outcome | None                 # after a person changed something in a finished job
# tools
class Tool(Protocol): name: str; description: str; schema: type[BaseModel]; verb: Verb
    effect: bool                                                                  # False: may simply be run again after a crash
    def available(self, ctx: ToolContext) -> bool
    async def __call__(self, ctx: ToolContext, args: BaseModel) -> ToolResult     # .text for the model, .data for the event log
# jobs
async def jobs.state.move(session, events, job, status, *, at, waiting_for="", actor="engine")   # the only way to change `status`: it keeps
                                                                       # the clocks and writes `job.status`
def jobs.asking.asked(points, *, already, most, short_answer) -> list[bool]   # which open points are put to a person; pure
def jobs.guesses.open_guesses(clauses, questions, claims, evidence, materials) -> list[Guess]   # every assumption still open, the heaviest first; pure
async def jobs.guesses.guesses_of(session, job_id) -> list[Guess]      # the same, for whoever has not loaded the records
class Jobs:     async def create(self, wanted: JobCreate, person: Person, *, standing_id=None, key=None) -> JobRow
                async def detail(self, job_id, reader=None) -> JobDetail;  async def card(self, job_id) -> JobCard
                async def delete(self, job_id, person) -> None;  async def expire(self) -> int   # retention
class Workspaces: async def clear_deleted(self) -> int                 # in the worker: removes the sandbox workspaces of deleted jobs
# standing
class Scheduler: async def run_due(self) -> int                        # starts standing work, and compares its results
class Endings:   async def pause(self, s, row, reason, at) -> None     # it stands on the desk until a person has looked
# system
class Heartbeat: async def beat(self) -> None                          # what the worker sees of the sandbox and of search, for `GET /system`
# sandbox
class Sandbox: async def exec(self, job_id, argv=None, *, shell=None, timeout=60, stdin="", env=None, cwd=".", loopback=False) -> ExecResult
               put(...); get(...); list(...); browse(job_id, request: BrowseRequest) -> BrowseResult
```

## Life of a job

`triage → brief → work → check → done`

- **Triage**: direct answer or substantial work; title; kinds of deliverable; clauses with origin; open points. Direct answers skip the brief but not citations. A point with nothing to assume sets status `waiting` when nothing independent can proceed.
- **Brief**: clauses, success and check plan are stored as version 1. The agent has no tool to weaken them. A person's edits create a new version and mark affected checks stale.
- **Work**: the lead loop. Each turn: read the inbox → build context → reserve → call → settle → run tools → append events. Model and tool calls are cancellable asyncio tasks, so *Stop* and *Apply now* interrupt immediately. Commands are recorded as `received` and then `applied` at a step.
- **Check**: code checks first, then the claim review, then a clean-context reviewer that sees the brief, the deliverables and check output, never the worker's own summary. Failures return to work at most `max_repairs` (2) times with the failure text. When the sandbox or the gateway is down, the job waits and runs the missing checks again, three times, before it goes out with a check that could not be made. A brief that a person changes during the last checks is new work.
- **Done**: `Gate` computes `complete` only if every required check passed or was waived by a person; `partial` when something useful exists; `blocked` when nothing verifiable does; `cancelled` on request. Gaps come from check records.
- **Finish** (a command) stops the work and goes straight to the checks, for "deliver what you have". While a job runs, `if_stopped_now` is what the gate would decide at that moment.
- **Revise** reopens a finished job, keeping sources, claims, locked passages and approved material.

**One model** does everything a job needs: it reads the request, works, and writes summaries and handovers. The review model, if one is named, only judges.

**What a person said** is decided in one place, `sources/said.py`: the request, instructions that were not withdrawn, answers, and lines that a person wrote or said yes to. A line has one of five origins: `read` (a model worded it from words of the person, which stand beside it in `words`), `written`, `confirmed`, `kept` (from a sentence somebody kept for all jobs) and `assumed`. `evidence/carried.py` says whether the words carry a line; a figure, date, unit or "not" that they do not have makes it `assumed`, and so does a "not" that it leaves out.

**Open points and guesses.** Something nobody has settled is one row in `questions`, with a number (`p2`), what the work assumes, why, and what a wrong guess would change: `recipient`, `cost`, `result` or `little`. Triage and the tool `open_point` fill the same shape, and `jobs/asking.py` decides whether the person is asked: always without an assumption, otherwise only when a wrong one matters and there is room (two at the start, three open at once later), and never for a short answer. A later point about the same line or with the same question replaces the earlier one, which stays in the record; a guess never replaces a question that waits for an answer. `jobs/guesses.py` is the one list of assumptions that are still open; the outcome, the reviewers, an approval, the agent and the page read it there. A yes to an assumed line, or other words for it, answers the guesses about it. A guess ends when a person says yes, answers or changes the line, or when a claim with its words is found in a source and judged supported.

**Material.** Whatever is handed over is one item of the job, with a letter that never changes and is never given to another item, a name that no other item has, and a use: `facts`, `change`, `look`, `follow` or `background`. The use says whether it may be quoted. It is the default, guessed, or chosen by a person, and a guessed `follow` counts as `facts` until a person chooses it (`Item.use`). Items come with the request, an instruction, an answer or a revision, in the same transaction, or by themselves while the job runs. A removed item keeps its row; one that is cited cannot be removed.

**Promises.** A deliverable can promise to be a changed copy of an item, to repair it, to look like one, or to deal with all of some. The columns are written by `Deliverables.add` and `promise`, and the checks watch them.

**Rules.** `JobRow.rules_version` says which checks a job needs: each has a `since` and an `until`. A job that ended is judged by the rules it ended under, whoever waives something in it later. A revision takes the newest.

**What was proved.** A check can say in one sentence what it `shows`, and what was `not_tried`. The gate puts at most four of each into the outcome, those of the checks made for this kind of result first.

**Models** of a job can be changed at any time: from the next step on, or, once it has ended, for its next round.

**Migrations** ship inside the package (`store/migrations`). The API applies them when it starts and the worker waits for them.

**Durability.** The supervisor claims jobs with `FOR UPDATE SKIP LOCKED`, a lease and an `epoch`. Every write checks the epoch, so a worker that lost its lease cannot act. On restart: unfinished model calls are re-sent, tool calls marked `effect=False` are re-run, and any action left `executing` becomes `unknown`.

**When the database is lost.** While it is away the API answers 503, chores try again, and running jobs stop within one lease (45 s); they go on from the last recorded step when it is back. When its volume is gone, everything but the contents in `blobs` and the master key in `keys` is gone with it, and neither is of use alone: names, jobs and which file belongs to what are only in the database. Stored contents that no row refers to are removed once they are a day old, but only beside their own database: both carry the identity of the installation (`installation.identity`, and the file `installation` in `blobs`), and while the two differ or one is missing nothing is removed, Setup, Health says so, and a person restores the right one or accepts the files (`store/pairing.py`). A store without files becomes a pair with whatever database it starts with.

**Context** is a pure function of stored records (`engine/context.py`): instructions and tool specs → the request, word for word → notes → the conversation → how things stand now (brief, limits, decisions, corrections, open questions, locked passages, all verbatim, with money, time and context left). What changes with every step comes last, so that gateways can cache the rest. Old tool results are replaced by a pointer that `recall` can reopen when the window passes 60 %. Summarising is the last resort, at 85 %, and only when the older steps take enough room for it to help. A model with a small window gets short tool descriptions like any other, and of the tools as many as fit in about a third of it, the most needed first; the job says which are missing.

**Supplied files** are listed in the first message, after the request: the name of each, its size and what could not be read of it, at most forty, because requests often do not mention what was attached. Their text is not in it; the agent opens them. In the sandbox a job's folder has `supplied/` (the files as they were given), `sources/<number>.txt` (the text of every source that was opened, so that programs can work on it; `.csv`, `.tsv`, `.json` and `.xml` keep their ending) and `deliverables/` (the current versions). `tools/workspace.py` brings it up to date before it is used.

**Live events** are snapshots, never stored: `activity` `{activity, strand_id?}` and `draft` `{strand_id, text, deliverable_id?, filename?}`. A draft with a deliverable is that file while it is being written.

**Stall ladder.** Progress means a new source, claim, deliverable version, passing check or milestone. Repeated call+result fingerprints, short cycles, or 6 steps without progress → nudge → require a different approach → fresh context from a structured handoff → stop and explain the obstacle.

**Delegation.** `delegate` starts up to `max_assistants` read-mostly strands at depth 1, inside the parent's budget and permissions. They return findings with source ids. Only the lead writes deliverables.

## Trust

- **Citations.** The worker calls `cite` with a claim, a source id and a verbatim quote, then writes `[^c12]` after the claim. Located (code) and supported (reviewer) are separate states. Differences in numbers, units, dates or negation raise warnings that a fuzzy match cannot hide.
- **Claim marks.** `ClaimMark` gives the words a claim stands behind, computed by the server from the position of `[^c12]`, as offsets into the text of that version.
- **Actions.** `fingerprint` = SHA-256 of canonical JSON of tool, definition hash, payload, destination, terms and attached content hashes. The approval card is rendered from the stored row, and execution uses the same bytes. One approval, one execution.
- **Roles.** An owner may do everything. A member starts jobs and steers their own. An approver also decides on actions of jobs that they requested or that name them. A viewer only reads the jobs that name them: every route that changes something refuses, also for jobs they requested in an earlier role, whose unfinished work stops when somebody becomes a viewer (`organisation/access.py`, `jobs/departure.py`).
- **Exposure.** Each job carries two sticky bits: read private material, read untrusted material. An action is always the third, a way out, so in a job with both it always asks, whatever the permission says.
- **Injection.** Text from sources is data. Authority never comes from content; policy is code outside the model.
- **Secrets.** AES-256-GCM, key in the `keys` volume, row id and host as associated data, write-only in the API.

## Gateway

`openai` 3.x is transport only (`max_retries=0`); it uses **httpx2**, so tests use `httpx2.MockTransport` or the mock gateway, never respx. Own accumulator: a new non-empty id at the same or missing index starts a new call; ids and names are set once; only arguments append. Adapters `chat`, `responses` and `messages` (Anthropic), all stateless; presets are data that choose the format, the path and the sign-in. Signing in is one small interface (`gateway/sign_in/`): a key, an AWS signature, or a token from Entra, Google or another OAuth server, renewed ahead of its end by one request for all callers and kept in memory only. Redirects are not followed. Prices are `Decimal` per token; missing, null and `-1` mean unknown, never zero. Cost basis: reported → computed → unknown. Retries only for 408/429/5xx/connection errors before output is committed, honouring `Retry-After`, each one in the ledger. Errors learned in use (no tools, no schema, tools need Responses) update the model's capabilities as `learned`.

## Prompts

Every prompt is a file in `backend/dobby/prompts/text/<name>.md` with front matter (`name`, `version`, `purpose`, `inputs`). The part before `=== user ===` is the system message; the part after it holds the material of the case, so that text from outside never reaches the system message, and a stored version cannot move it there. Tool descriptions are prompts named `tool.<name>`. Versions in the database replace a shipped wording for one model or for all; `prompts.current(name, model=…)` picks model, then all, then shipped, and falls back when a stored version no longer fits the inputs. `JobRow.prompt_versions` records what a job used.

`backend/evals/` holds the cases (split by topic into train, dev and held-out), deterministic graders, the paired comparison, the gate and the GEPA optimiser; see its README. A candidate is put in use only if it is better on dev (sign test, α = 0.10), not worse on held-out, loses no safety case, and every case was answered.

**Learning**: jobs yield candidate lessons only, each with an event that is really in the record. Its words are shown only to people who may see that job. A person puts one in use. A trial does the same unfamiliar tasks with and without the lesson at the same cost and concludes better, worse or insufficient evidence. Memories are advice in the context: limits, permissions and checks never read them.

## HTTP API (all under `/api`)

| Method and path | Body → Response |
|---|---|
| `GET /session` · `POST /session` · `DELETE /session` | → `Session` · `SignIn` → `Session` |
| `GET /desk` · `POST /desk/seen?at=` | → `Desk` |
| `GET /jobs?status=&q=&standing=&before=&limit=` · `POST /jobs` | → `list[JobCard]` · `JobCreate` → `JobDetail` |
| `GET /jobs/{id}` · `DELETE /jobs/{id}` | → `JobDetail` |
| `GET /jobs/{id}/trace?after=&limit=` | → `list[TraceEvent]` |
| `GET /jobs/{id}/spend` | → `list[SpendEntry]` |
| `POST /jobs/{id}/commands` | `CommandCreate` → `Command`; `materials` and `places` with an instruction or a revision |
| `POST /jobs/{id}/clauses` · `PATCH /jobs/{id}/clauses/{cid}` | `ClauseEdit` → `Brief` |
| `PATCH /jobs/{id}/limits` | `Limits` → `EffectiveLimits` |
| `PUT /jobs/{id}/people` | `JobPeople` → `JobDetail`; replaces everyone who was named |
| `PATCH /jobs/{id}/model` | `{"model": ref, "review_model": ref}` → `JobDetail`; also for a job that has ended |
| `POST /jobs/{id}/questions/{qid}/answer` | `QuestionAnswer` → `Question` |
| `POST /jobs/{id}/actions/{aid}/decision` | `ActionDecision` → `Action` (409 if the fingerprint changed) |
| `POST /jobs/{id}/actions/{aid}/resolve` | `{"happened": bool, "note": str}` → `Action`; settles an `unknown` |
| `POST /jobs/{id}/checks/{cid}/waive` | `CheckWaiver` → `Check` |
| `POST /jobs/{id}/checks/{cid}/rerun` | → `Check`; the worker makes it again |
| `PUT /jobs/{id}/verdict` | `VerdictCreate` → `Verdict` |
| `GET /jobs/{id}/sources/{sid}` | → `SourceText` |
| `POST /jobs/{id}/materials` | `list[MaterialIn]` → `list[Material]`, those that were added. 409 once the job has ended: they go with a revision then |
| `PATCH /jobs/{id}/materials/{letter}` | `MaterialChange` → `Material` |
| `GET /jobs/{id}/deliverables/{did}/versions/{n}` | → `DeliverableContent` |
| `GET /jobs/{id}/deliverables/{did}/versions/{n}/diff?before={m}` | → `VersionDiff` |
| `POST /jobs/{id}/deliverables/{did}/versions` | `VersionCreate` → `Deliverable` |
| `POST /jobs/{id}/deliverables/{did}/locks` · `DELETE /jobs/{id}/deliverables/{did}/locks/{lid}` | `PassageLock` → `Deliverable`; settles or releases wording without a new version |
| `GET /jobs/{id}/deliverables/{did}/versions/{n}/pages/{p}` | → `image/png` |
| `GET /jobs/{id}/deliverables/{did}/versions/{n}/pictures/{name}` | → a picture that the Markdown shows |
| `GET /jobs/{id}/deliverables/{did}/versions/{n}/site/{path}` | → redirect to `/site/~{token}/{path}`: the site with a sandboxing CSP, for a frame that sends no cookies |
| `GET /jobs/{id}/deliverables/{did}/versions/{n}/download?format=` | → file; 409 `not_ready` while the worker is still making the PDF: ask again a little later |
| `POST /files` (multipart) · `GET /files/{id}` · `GET /files/{id}/content` · `DELETE /files/{id}` | → `FileInfo` · → file. A file that a job uses is deleted with its last job |
| `GET /standing` · `POST /standing` · `PUT /standing/{id}` · `DELETE /standing/{id}` · `POST /standing/{id}/run` | `StandingWrite` → `StandingWork` |
| `POST /hooks/{token}` | any JSON → 202; one run per delivery id |
| `GET /gateways/presets` · `GET /gateways` · `POST /gateways` · `PUT /gateways/{id}` · `DELETE /gateways/{id}` · `POST /gateways/{id}/refresh` | `GatewayWrite` → `Gateway` |
| `POST /gateways/recognise` | `PastedSecret` → `SecretGuess`, by the form of the text alone; nothing is stored, logged or sent on |
| `GET /models?q=&gateway=` · `PATCH /models?ref=` · `POST /models/probe?ref=` | → `list[ModelInfo]` / `ModelInfo` |
| `GET /settings` · `PUT /settings` | `Settings` |
| `GET /people` · `POST /people` · `PUT /people/{id}` · `DELETE /people/{id}?successor=` | `PersonWrite` → `Person` |
| `GET /connections` · `POST /connections` · `DELETE /connections/{id}` · `POST /connections/{id}/refresh` · `PATCH /connections/{id}/tools/{name}` | → `Connection` |
| `GET /memory` · `POST /memory` · `PUT /memory/{id}` · `DELETE /memory/{id}` · `POST /memory/{id}/trial` · `GET /memory/{id}/versions` · `POST /memory/{id}/revert` | → `Memory` / `list[MemoryVersion]` |
| `GET /learning` · `GET /prompts` · `GET /prompts/trials` · `POST /prompts/{name}/activate` | → `LearningReport` / `list[PromptVersion]` / `list[Trial]` |
| `GET /system` · `GET /health` (no sign-in) | → `SystemStatus` · → `Health` |
| `GET /events?after=` (SSE) | `TraceEvent` with `id: seq`; ephemeral `event: live` carries a `LiveEvent` and has no id. The stream opens with `event: ready`, whose id is where it starts. It closes after five minutes, when the person signs out, and whenever people change, so that reconnecting checks again who is listening. What concerns no job goes to everybody, and names who did it to owners only |

Errors are `{"error": {"code": str, "message": str, "detail": {}}}`. Messages say what happened and what to do next.

### Event types

`job.created job.phase job.status job.title job.deleted brief.changed question.asked question.answered command.received command.applied step.started step.finished model.called tool.started tool.finished material.added material.changed source.added claim.added claim.reviewed conflict.found deliverable.added deliverable.promised deliverable.version deliverable.rendered deliverable.passages deliverable.stale fact.changed check.planned check.started check.finished action.proposed action.decided action.started action.finished action.voided strand.started strand.finished milestone decision spend limits.changed model.changed model.degraded stall.entered stall.left outcome verdict standing.changed notice memory.changed prompt.changed gateway.changed settings.changed`

The web app treats an event as "something about this job changed" and refetches; only `live` carries content to draw directly.

## Engineering rules

- Python 3.14, typed throughout, `ruff` (line length 100) and `ty` clean. Small modules with one responsibility; files over ~350 lines are a smell. No `utils.py`.
- No global state. Time comes from `core.clock.Clock`, ids from `core.ids`. Settings are read once.
- Tests run against real Postgres and the mock gateway, not mocks of our own code. Test behaviour named in the spec.
- Comments explain why. No commented-out code, no TODOs without a sentence saying what is missing.
