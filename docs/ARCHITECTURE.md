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
engine/         supervisor, loop, phases, the view of an agent, stall, inbox, strands; `worker.py` starts it

jobs/           creating, steering, sharing and deleting jobs; the desk
standing/       schedules, triggers, comparing runs     learning/  what is kept, trials, prompt versions, report
tools/          what the model can call                 checks/    registry, runners, completion gate
deliverables/   versions, rendering, export, facts      evidence/  claims, matching, guards, support review
actions/        ledger, policy, executors               connections/  MCP
choices/        options weighed for a person who has to choose
gateway/        model client, adapters, registry        budget/    ledger

system/         heartbeat, what the Health page shows   sandbox/   client for the sandbox service
prompts/        text + registry (see Prompts)           sources/   fetch, search, extraction, intake, material
organisation/   people, sessions, access, settings

store/          tables, job states, events, blobs       core/      config, ids, clock, crypto, addresses, errors
contract/       public models (the web app's types are generated from these)
```

### Where to start reading

The first line of every module says what it is for. One job, from the request to the outcome:

| Step | Where |
|---|---|
| The request arrives | `api/jobs.py`, `jobs/creation.py` |
| A worker takes the job and leads it through its phases | `engine/supervisor.py`, `engine/run.py` |
| The brief is agreed | `engine/triage.py`, `engine/first_brief.py` |
| One step of the agent: what it sees, its question, its tools | `engine/work.py`, `engine/turn.py`, `engine/view.py`, `engine/calls.py` |
| The result is checked, repaired and judged | `engine/checking.py`, `checks/service.py`, `checks/gate.py` |
| The page shows it | `jobs/detail.py` |

| To add | Where |
|---|---|
| A tool | a class like those in `tools/`, listed in `engine/assembly.py`, with a prompt `tool.<name>` |
| A check | a class in `checks/kinds/`, listed in `checks/catalogue.py`, with its words in `checks/gap_words.py` |
| An effect outside | an executor (`actions/executors.py`), and a tool that calls `tools.proposing.propose` |
| A kind of gateway | a preset in `gateway/presets.py`, or in `gateway/providers.py` for a company that serves models itself; then `npm run codegen` |
| A route, a service, a table | see [backend/README.md](../backend/README.md) |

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
class Hiding: async def of(self, call) -> ModelCall   # gateway/hiding.py: without the secrets people handed over; `ModelClient` calls it
class ModelClient:  # gateway/client.py - the only way to call a model
    async def complete(self, call: ModelCall, on_text: OnText | None = None, on_call: OnCall | None = None) -> ModelTurn   # both receive all of it so far
    async def structured(self, call: ModelCall, schema: type[T]) -> T   # strict schema -> loose -> forced tool -> JSON mode -> prompted; one repair
@dataclass class ModelCall: model_ref: str; messages: list[dict]; purpose: SpendPurpose; system: str; tools: list[ToolSpec]; tool_choice: str; parallel_tools: bool; job_id: str | None; strand_id: str | None; run_id: str; max_output: int | None; reasoning_effort: str | None; temperature: float | None; prompts: Sequence[RenderedPrompt]

# budget
class Budget:
    async def reserve(self, call: ModelCall, estimate: Estimate, *, retry=False) -> Reservation    # atomic; raises BudgetExceeded / PriceUnknown
    async def settle(self, r: Reservation, usage: Usage) -> None
    async def release(self, r: Reservation) -> None
    async def summary(self, job_id: str) -> SpendSummary
    async def keep_for_closing(self, s, job_id, amount) -> None   # only reviews and the closing steps may use it
    async def work_cap(self, job_id) -> Decimal | None            # what a round may spend on work

# actions
class Actions:
    async def propose(self, job_id, tool, request, *, reason="", terms="", strand_id=None, replaces_id=None, once_more=None, action_id=None, epoch=None) -> Action
                                                                  # verb, destination, title and preview come from the executor
    async def decide(self, action_id, decision: ActionDecision, person: Person) -> Action
    async def run(self, action_id) -> Action                      # re-checks policy, consumes approval, executes stored bytes
    async def reconcile(self, job_id) -> list[Action]             # executing after a crash -> unknown
    async def resolve(self, action_id, happened, note, person) -> Action               # a person settles an unknown
    async def reconsider(self, job_id) -> list[Action]         # after the limits changed
    async def ask_again_since(self, session, job_id, moment) -> None   # an instruction of then was taken back
    async def void_outdated(self, job_id) -> bool                 # before a person is asked about a file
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
class Files:    async def receive(self, name, chunks, uploaded_by=None, *, origin=…) -> FileInfo    # streamed to disk; text and receipt; attachments in `with_it`
                async def intake(self, name, data, …) -> FileInfo;  async def peek(self, file) -> Peek   # `intake`: the same for bytes in memory
def sources.projects.open_project(path) -> Project;  read_member(path, member);  cleaned(path) -> bytes   # a zip, never unpacked to disk
class Materials:  # sources/materials.py: what people hand over to a job
    async def add(self, session, job, wanted: Sequence[MaterialIn], person, *, command_id=None) -> list[str]   # letters, given or the next; in the caller's transaction
    async def add_to_job(self, job_id, wanted, person) -> list[Material]
    async def change(self, job_id, letter, wanted: MaterialChange, person) -> Material
    async def of_job(self, job_id) -> list[Material]              # also what was replaced, not what was removed
async def items_of(session, job_id, *, also_replaced=False) -> list[Item]   # sources/material_rows.py: for tools, checks and the engine
async def readings(session, job_id, items) -> dict[str, Reading]  # sources/coverage.py: how much of each was read, by letter
async def not_quotable(session, job_id) -> dict[str, str]         # sources/quotable.py: sources that support nothing, with the reason
def named(items, wanted) -> tuple[Item, str] | None               # "B", "contract (2).docx", "B/src/app.py" -> item, path inside it
# core
class LimitedProcess: async def run(self, module, request: bytes) -> bytes | None   # core/limited.py: whatever opens files of others, with limits on time and memory

# evidence
class Evidences: async def claim(self, job_id, text, kind, quotes: Sequence[QuoteIn] = (), working="", *, inputs=(), guesses=(), strand_id=None) -> Claim
                 async def review(self, job_id, model_ref) -> ReviewResult        # support judgements, then the sceptic pass
# deliverables
class Deliverables: async def write(self, job_id, deliverable_id, data: bytes, author, note, base_version=None, filename="") -> DeliverableVersion
                    async def add(self, s, job_id, kind, title, filename="", *, used=None, base_file_id=None, look_file_id=None, repairs=False, covers_file_ids=()) -> DeliverableRow
                    async def promise(self, job_id, deliverable_id, *, base_file_id=None, look_file_id=None, used=None, beside=None) -> None   # what only turns out later
                    async def render(self, deliverable_id, version) -> int         # page PNGs via sandbox; returns count
                    async def export(self, deliverable_id, version, fmt) -> ExportedFile   # citations survive as numbered notes; made in a `LimitedProcess`
# checks
class Checks: async def plan(self, job_id) -> list[Check]
              async def run(self, job_id, *, patient=False, may_wait=False, again=(), before_sending=False) -> list[Check]
                                                                                   # before_sending: without what looks at actions
                                                                                   # patient: raises Unavailable when something a check needs was down
              async def list(self, job_id) -> list[Check]                          # a result that something has overtaken shows as stale
              async def waive(self, job_id, check_id, reason, person, *, also=()) -> Check     # all or none; holds only while the work stays as it is
              async def rerun(self, job_id, check_id, person) -> Check             # sends a finished job back to its check phase
class Gate:   async def decide(self, job_id, *, epoch=None, ended_by=HANDED_IN, made=None) -> Outcome   # the only writer of final statuses
              async def preview(self, job_id) -> Outcome                           # what `decide` would say now; writes nothing
              async def cancel(self, job_id, *, by) -> Outcome
              async def reconsider(self, job_id) -> Outcome | None                 # after a person changed something in a finished job
# tools
async def tools.proposing.propose(actions, ctx, tool, request, *, reason="", terms="", replaces_id=None, once_more=None) -> ToolResult   # how every tool asks for an effect
class Tool(Protocol): name: str; description: str; schema: type[BaseModel]; verb: Verb
    effect: bool                                                                  # False: may simply be run again after a crash
    def available(self, ctx: ToolContext) -> bool
    async def __call__(self, ctx: ToolContext, args: BaseModel) -> ToolResult     # .text for the model, .data for the event log
# jobs
async def store.job_state.move(session, events, job, status, *, at, waiting_for="", actor="engine")   # the only way to change `status`: it keeps
                                                                       # the clocks and writes `job.status`
def jobs.asking.asked(points, *, already, most, short_answer) -> list[bool]   # which open points are put to a person; pure
def jobs.guesses.open_guesses(clauses, questions, claims, evidence, materials) -> list[Guess]   # every assumption still open, the heaviest first; pure
async def jobs.guesses.guesses_of(session, job_id) -> list[Guess]      # the same, for whoever has not loaded the records
class Jobs:     async def create(self, wanted: JobCreate, person: Person, *, standing_id=None, key=None) -> JobRow
                async def detail(self, job_id, reader=None) -> JobDetail;  async def card(self, job_id) -> JobCard
                async def delete(self, job_id, person) -> None;  async def expire(self) -> int   # retention
class Rounds:   async def vet(self, job_id, wanted: CommandCreate, person) -> RoundTerms       # before any transaction; refuses in words
                async def open(self, session, job, command, terms, *, from_round=None) -> RoundRow   # everything in the caller's transaction
class RoundHistory: async def of_job(self, job_id) -> list[Round];  async def detail(self, job_id, number) -> RoundDetail
class Commands: async def send(self, job_id, wanted, person) -> Command;  async def change(self, job_id, command_id, wanted: CommandEdit, person) -> Command
class Workspaces: async def clear_deleted(self) -> int                 # in the worker: removes the sandbox workspaces of deleted jobs
class Whys:     async def of(self, job_id, ref, person) -> Why         # from the records, never by a model. Every type of event has a sentence in `why/titles.py`
# standing
class Scheduler: async def run_due(self) -> int                        # starts standing work, and compares its results
class Endings:   async def pause(self, s, row, reason, at) -> None     # it stands on the desk until a person has looked
class Runs:      async def start(self, row, occasion) -> JobRow | None   # one run at a time. One that waits for a person is told to finish
                                                                       # by `NEXT_RUN` when the next is due; the occasion stays due until it has
# system
class Heartbeat: async def beat(self) -> None                          # what the worker sees of the sandbox and of search, for `GET /system`
# sandbox
class Sandbox: async def exec(self, job_id, argv=None, *, shell=None, timeout=60, stdin="", env=None, cwd=".", loopback=False) -> ExecResult
               put(...); get(...); list(...); browse(job_id, request: BrowseRequest) -> BrowseResult
```

## Life of a job

`triage → brief → work → check → done`

- **Triage**: direct answer or substantial work; title; kinds of deliverable, where each is used and what they promise about the files; lines with the words they were read from; open points; the kept sentences that fit, by number. Code overrules "one short answer" when there is something to change, more than one file, a deadline, a budget or an effect outside. What a point assumes is a line of the brief too, marked as assumed. A point with nothing to assume stops nothing here: everything else goes on, and the job waits for the answer when it is handed in.
- **Brief**: clauses, success and check plan are stored as version 1. The agent has no tool to weaken them. A person's edits create a new version and mark affected checks stale.
- **Work**: the lead loop. Each turn: read the inbox → build context → reserve → call → settle → run tools → append events. Model and tool calls are cancellable asyncio tasks, so *Stop* and *Apply now* interrupt immediately. Commands are recorded as `received` and then `applied` at a step.
- **Check**: code checks first, then the claim review, then a clean-context reviewer that sees the brief, the deliverables and check output, never the worker's own summary. Failures return to work at most twice (`engine/kit.py`) with the failure text. When the sandbox or the gateway is down, the job waits and runs the missing checks again, three times, before it goes out with a check that could not be made. When money or a model is missing for a check, it waits for a person as it does during the work. A review that failed and comes back with the work unchanged is made once more, without the agent's reason, which is kept beside it; then it is over. A brief that a person changes during the last checks is new work.
- **Done**: `Gate` computes `complete` only if every required check passed or was waived by a person; `partial` when something useful exists; `blocked` when nothing verifiable does; `cancelled` on request. Gaps come from check records. Checks that one cause leaves open are one part of the `Digest` (`checks/causes.py`), and are accepted together. The digest says what a person decides, what Dobby still puts right and where to look. Code writes all of it (`checks/fallback.py`). As a round ends, a model may put it in words of the work (`checks/digest.py`), and only what stands every test of `checks/drafts.py` is used, so it can hide nothing. Answers wait until somebody starts one round for all of them (`jobs/answering.py`).
- **Closing** (`engine/ending.py`, `closing.py`) follows a *Finish*, a deadline that is near and a standstill. Assistants stop and hand over what they have. When a promised file is empty, or older than the newest report, the lead gets at most three steps to write down what there is, in a view of nothing but findings, reports and files, paid from an amount that was kept for it from the first step. If it cannot, code stores the findings. Then the checks run, and nothing is sent back. Before a deadline this begins a tenth of the round's time ahead, at least three minutes and at most a third of a short one. The outcome says why the work ended (`ended_by`).
- **Finish** (a command) ends the work, for "deliver what you have". While a job runs, `if_stopped_now` is what the gate would decide at that moment.
- **Revise** opens the next round of a finished job, with everything it has found so far.

### What was asked

**One model** does everything a job needs: it reads the request, works, and writes down what it needs of steps that leave its view. The review model, if one is named, only judges.

**What a person said** is decided in one place, `sources/said.py`: the request, instructions that were not withdrawn, answers, decisions about a result, and lines that a person wrote or said yes to. The instruction that opens a round after decisions is put together by code and quotes checks, so of that only the words that somebody typed into an answer count. A reviewer is told the decisions themselves, and beside a line that it judges again what a person read and accepted there. A line has one of five origins: `read` (a model worded it from words of the person, which stand beside it in `words`), `written`, `confirmed`, `kept` (from a sentence somebody kept for all jobs) and `assumed`. `evidence/carried.py` says whether the words carry a line; a figure, date, unit or "not" that they do not have makes it `assumed`, and so does a "not" that it leaves out.

**Rounds.** Round 1 is the request, and every revision of an ended job opens the next one, in the transaction that stores it (`jobs/rounds.py`). A revision while a round is under way is an instruction to that round. Money and working time count anew for each round, a deadline that has passed is dropped, and every other limit holds for good; new limits and models can come with the revision. When the gate decides, `jobs/snapshots.py` keeps what the round ended with: lines, answers, fixed passages, shared values, what each item of the material was for, mode and rules, versions, checks with what they were based on, and the disagreements between sources, which are only shown. `jobs/restoring.py` puts all of that back, with the instructions of that round, either because a revision names an earlier round (`from_round`) or because somebody stops a round and keeps the result before it (`keep: "earlier"`, which stays with the instruction; the gate puts everything back and the round is then `set_aside`). Material that was taken away or put to another use since stands as it did then, and what came later is taken away; a secret that was hidden since stays hidden. The old bytes become a new version, and an old result of a check counts while its basis is the same, so nothing is paid for twice. Files, sources and actions of the rounds in between stay in the record and out of the result (`deliverables/present.py`, `JobRecords.is_left_behind`); what was done outside is told with the outcome. A gap that a person accepted is remembered: if the check fails again, the agent is not sent to repair it, and the person is asked again, unless they have said something about that line since.

**Instructions** are in force word for word until a person takes them back. Beside the work, `engine/amending.py` asks the model which words are a new requirement and which line they change. Code looks the words up in the instruction. A new line gets the words themselves as its text when the model's sentence lost or added a figure, a date, a unit or a "not". A line that is changed keeps its text, and the words stand beside it (`Clause.changed_by`), as does an answer that is not a yes. No model removes or rewrites a line, and a limit is never read out of an instruction. A short answer that has grown into a piece of work gets its brief and files this way before the next step. The checks wait for the reading, at most a minute. An instruction, or an answer that is not a yes, stands in the way of `complete` until an agent has answered with it in view (`seen_at_step`). A yes to a guess changes nothing but the guess, also after the end.

**Standing work.** Runs of one piece of work never overlap, and a repeated occasion starts nothing (`standing/runs.py`). A run that waits for a person gives way to the next one, but not before the person has had an hour since it began to wait: webhooks that call every minute would otherwise end each run a minute after it asked. Nothing is lost meanwhile. Deliveries wait and run in turn, a schedule stays due unless late runs are not wanted, a page is looked at afterwards. Three runs in a row that nobody answered pause the work, so at most three hours of deliveries wait; up to 200 are held, also while Dobby itself has paused the work, and only then is the sender told to come back later. "Run it now" is a person's word: whatever the run waits for, it finishes with what it has, and the new one comes before all deliveries. Turning the work off takes that back.

**Open points and guesses.** Something nobody has settled is one row in `questions`, with a number (`p2`), what the work assumes, why, and what a wrong guess would change: `recipient`, `cost`, `result` or `little`. Triage and the tool `open_point` fill the same shape, and `jobs/asking.py` decides whether the person is asked: always without an assumption, otherwise only when a wrong one matters and there is room (two at the start, three open at once later), and never for a short answer. A later point about the same line or with the same question replaces the earlier one, which stays in the record; a guess never replaces a question that waits for an answer. `jobs/guesses.py` is the one list of assumptions that are still open; the outcome, the reviewers, an approval, the agent and the page read it there. A yes to an assumed line, or other words for it, answers the guesses about it. A guess ends when a person says yes, answers or changes the line, or when a claim with its words is found in a source and judged supported.

### What was handed over

**Material.** Whatever is handed over is one item of the job, with a letter that never changes and is never given to another item, a name that no other item has, and a use: `facts`, `change`, `look`, `follow` or `background`. The use says whether it may be quoted. It is the default, guessed, or chosen by a person, and rules bind only when a person says so: a guessed `follow` counts as `facts` until then (`Item.use`). The start sheet sends the letter each item had there (`MaterialIn.letter`), because the request names items by it; one that is taken is refused. What looks like a secret is hidden until a person says otherwise (`show_secrets`), at the start or later. Items come with the request, an instruction, an answer or a revision, in the same transaction, or by themselves while the job runs. A removed item keeps its row; one that is cited cannot be removed. Triage may give a use to an item that nobody chose one for; that counts as a guess of Dobby. With `follow` it is a choice of the person when their own words are quoted, name the file and ask to be held to it, and otherwise a suggestion, which stands at the item and among the assumptions until somebody takes it.

**What a use does.** One rule in `sources/quotable.py` says which sources support nothing: those of an item that is not quotable, was taken away or was replaced. `cite` refuses them, the reviewers never see them, a claim that rests on one counts as not found, and `not_quoted` fails. What is there for its look is not read either, and in the sandbox there is only its base, in `looks/<letter>/`. The rules of a `follow` item are listed once by a model, each looked up in the file by code (`engine/rules.py`), shown to the agent as somebody else's words, and judged together by `rules_followed`. They are not lines of the brief, so they can neither set a limit nor permit anything.

**How much was read** is counted from `material_parts`: ranges of a source that stood in a result, once the question with that result was sent to a model and answered. What was cut off on the way does not count until `recall` brings it back (`engine/shown.py`). `sources/coverage.py` turns the ranges into pages, files of a project or a share. What only a program opened is said apart. `material_covered` fails when a deliverable has to deal with all of an item and part of it was not read, or when a `facts` item was never opened; anything else it only tells. A formula that was never calculated was read: it is all that the cell holds.

### What is made

**Promises.** A deliverable can promise to be a changed copy of an item, to repair it, to look like one, or to deal with all of some. It also says where it is `used` (`here`, on `paper`, `elsewhere` in another program), which decides what the app offers first, and in `beside` the one line that whoever asked has to know and the file cannot say. Triage names the first and `register_file` can correct it; the second belongs to one version and is set anew with each. The columns are written by `Deliverables.add` and `promise`, and the checks watch them.

**Looks.** `Looks.of_file` reads what a PowerPoint or Word file looks like, once for each content (`looks`), in a process with limits: colours, typefaces, layouts, what every page will say, and an empty file to build on. That base is made by a list of what may stay (masters, layouts, themes, styles, header and footer, their pictures, and a company's sensitivity label). Of the words in a header or footer only the letterhead stays: the company, how to reach it and the numbers of the pages (`looks/running.py`). A number, date, party or title belongs to that one document. So does the web or mail address of anybody but the sender, who is known by the company that the file names as its own, or by an address that fits a company beside it. Where nobody can tell, the words go and the drawing stays. Whatever is not on the list is gone, and an element that pointed to it goes too, because Office offers to repair a file with loose ends. Dobby's own look, a given one and a borrowed one go the same way through `exports/deck_style.py` and `exports/word_styles.py`. A deck with at least three layouts that have a title and a body is filled: each slide goes to the layout whose places fit, found by their type and area and never by their name. One with fewer lends only its colours and typefaces, and the row says so before *Start*. The agent gets colours, typefaces and names of layouts as somebody else's words. `look_followed` compares the finished file with the look, and `nothing_left_over` looks for sentences and unusual figures of the example and for whoever wrote it (a name that only stands in its text is not found by itself), except what the request, another source or the master says too. The look of a page is not checked, and the outcome says so.

**Choices.** When the brief or an instruction asks to choose, compare options or recommend (`jobs.to_choose`), and only then, the agent has `weigh_options`. It sets out options, criteria and values, and code does the rest (`choices/`). Every value has a claim that says it, the person's words, or a stated reason; one that nobody knows stays unknown. A figure that the claim gives for another option is refused, and so is a limit whose figure is not in the words that are said to set it. How much a criterion counts (none, little, some, much, most: each step twice the one before) is their word or an assumption, which is asked as one question only when one step less or more changes what comes first. Two options are compared criterion by criterion, by the difference as a share of the larger value, so an option more or another order changes nothing between them (`weighing.py`). What an unknown value or a range could do is worked out at both ends. A result is called close when an assumption one step off, an open value, or a value 5 % off (20 % where it is a judgement) would change it (`swaying.py`). When the options are people, everything is set out and nobody is ranked, and an attribute that the law protects is refused as a criterion; a question such as “which applicant” is not weighed as one about things (`refusals.py`). The sentence that recommends carries the claim of the choice, and `recommendation_matches` fails when it names another option without a reason, speaks against the one it names, or hides that it is close. Once the person has said more, a text without that mark passes as long as it compares nothing and goes for no other option: whether they still want the comparison is judged with the request. A week of the year and a time of day count from no zero, so they are refused as values. A person changes how much something counts on the page. That is their word: it stays when the agent weighs again, until they say something else, goes back with a round, and is news to the agent. It asks no model: the result and the check are worked out at once, also for a job that has ended. `workbook.py` writes the same sums as formulas.

**Changed copies.** An item to be changed lies in `supplied/`, as it is, and in `work/`, where the agent changes it. Line ends and a byte order mark that a program lost on the way are put back when it is handed over. After each program that touched it, the difference is stored as a patch (`tools/workcopy.py`), and the one a person downloads applies inside the project's own folder, so a workspace that the sandbox has forgotten is made again with its changes. What could not be stored, because the sandbox was away or the program was broken off, is stored after the next program or at the end of the step. A worker that takes a job over compares everything after the first program. After going back to an earlier round it starts from the version that stands again. `reproduce` runs a command on an untouched copy in a workspace of its own and records whether it showed the fault: the exception and place of the trace the person gave, or an assertion of the test. A test that stops by itself, for want of a function that only the repaired version has, does not count (`tools/failures.py`). For each version of a copy a chore of the worker makes the patch and the lines that differ (`deliverables/changes.py`); of Word files, slides, workbooks and PDF it compares the words and makes no patch. `patch_fits` applies the patch to the person's bytes, `files_changed` tells what was changed, and `fails_then_passes` runs what showed the fault once more on clean copies of both, and with the person's own tests where the copy changed them. When something it needs is not in the sandbox, the job ends Partial with "Cause found, repair not run", the patch and the command.

**Pictures for a model.** A tool returns pictures; `tool_calls.data` keeps their hashes and what each shows, and the garbage collector keeps the bytes for as long as the call exists. They follow all results of their turn in one message, at most eight and a quarter of the room, and stay until the next cut; after it those of the last step stay, and older ones are named in words. One counts as 2,000 tokens everywhere (`core/tokens.py`). The bytes are put in only when the question is sent (`engine/pictures.py`), so the same conversation goes on with a model that does not see: it gets the words. `look_at` is offered when there is something whose look matters and the model sees, or the review model does; that one then says what is there, and none of it can be quoted. A page of the material counts as looked at once a model that sees was sent it, be it the agent's own or the review model.

**The form of a result.** The kind says what a result is, not what it looks like: a page, a sheet or words can all be the `document` or the `answer` that was promised. Whoever writes gets a prompt on choosing the form (`engine/equipment.py`, `_form`). A model that may make pages and drawings gets `form` (about 1,100 tokens); the long guides on making them wait behind `read_file` as `guides/pages.md`, `guides/drawing.md` and `guides/questions.md` (`ToolContext.guides`), so a job that needs only words does not pay for them. They are not files of the workspace, because what comes from there is marked as material that gives no instructions. Every other model gets `form.words` (about 300 tokens): words, tables, sheets of text and files from data, and the first line says when only a page or a drawing would have done. A short answer gets `form.words` from every model, because most are words; for one that may make pages its last line names `guides/form.md` instead.

**Who may make pages.** `ModelInfo.makes_pages` is what a person set, and otherwise worked out (`gateway/facts.py`): yes for a model that somebody states to cost at least $10 for a million tokens of output, to reason, to call tools and to read more than 32,000 tokens. Nobody states how large a model is, and a small one made pages on which people would have acted wrongly, so what is not known counts as small.

**Pages for use.** Since rules 3 every single `.html` file is such a page unless it is software, a design, slides or the changed copy of a page that the person gave (`JobRecords.is_page`); before, one had to be promised as `interactive`, a kind that only older jobs have. The page is one HTML file. Its questions, answers and explanations stand in one block of JSON (`deliverables/content_block.py`), and marks on the elements let code use it: the prompt `interactive_page` says how, and is open to the agent as `guides/questions.md`, and added at once in an older job that promised one. Three checks open it in the sandbox: from disk, and in a frame with the same policy as the preview (`core/preview_policy.py`). `inline-libs` in the sandbox puts libraries and records into the file, among them `sandbox/shelf/page`, which gives an ordinary HTML page values to change, sources, maps, charts and a sheet for paper; reviewers get the page without those that are unchanged, known by their hash, and without long tables of what it worked out beforehand. The preview adds `deliverables/preview.js` to the page, which keeps in memory what a frame without an origin cannot store, reports faults, lets a person point, and asks the web app for what the frame may not do. The file that is downloaded never has it.

**Handing a page over.** The sandbox has a tool, `python -m dobby_check.pages`, that opens a page at two sizes, tries its values, prints its sheets and says what has to be mended. The agent is told to use it, and code uses it again on the very bytes that are registered (`deliverables/page_look.py`, in a workspace of its own). `submit` gives its faults back, twice in a round at most, and with them every `data-c` that names no claim of the job. Then the checks: `page_as_it_stands` reads the same answer, `fits_the_paper` looks for empty sheets and for the paper of the country, and `result_reviewed` has another model hold the page against the material, question by question, with the tool's pictures. Code compares the weights it gives: only `stop` keeps the job from being complete, `mend` goes back to the agent once, and `note` is kept. Without another model that review is not made and one line says so. Before its last attempt the agent is asked to write what a broken page has to say as words, in a file named after it (`plan-words.md` for `plan.html`); if the page still fails, `engine/checking.py` puts these words first and the page after them as another form, with its fault named. When a file changes, its other forms count as left behind until each is made again: `facts_agree` fails and names them, and the app does not offer them. A PDF is made from the others, so a new one leaves none behind.

**Ways out of a page.** The page posts `{dobby: 1, kind, id?}` with `claim {ids}`, `go {address}`, `file {name, bytes}` or `copy {text | picture}`. Ordinary links, downloads and `navigator.clipboard` become these by themselves. The app does one thing for each press that the browser saw and `preview.js` told of (`frontend/src/lib/pressing.ts`), and only what `lib/leaving.ts` allows. It answers `{dobby: 1, kind, id, done}`, and a claim only when it shows it, so that the page can show its own source after 250 ms. A page says "Saved" or "Copied" after `done: true` and not before. `preview.js` counts its ids upwards and the page tools theirs downwards, because both hear every answer. The other way there is `{dobby: 1, kind: "print"}`, after which the page prints itself.

### What the checks say

**Rules.** `JobRow.rules_version` says which checks a job needs: each has a `since` and an `until`. A job that ended is judged by the rules it ended under, whoever waives something in it later. A revision takes the newest.

**What was proved.** A check can say in one sentence what it `shows`, and what was `not_tried`. The gate puts at most four of each into the outcome, those of the checks made for this kind of result first. What is true of every result of a kind (`proved.USUAL`, and that only the writing model judged it) goes into `usual`, which the page keeps behind one word. `said` is what the agent wrote when it handed in, for example the cause of a fault. The `headline` is the agent's sentence only when the result is complete; `checks/words.py` writes that of a partial one from its heaviest gap.

**What a gap says.** A gap has two plain sentences for the person: `text`, what is wrong in the result, and `to_do`, what they can do about it. `finding` and `resolution` are exact, with the name of the check, and are for *Why* and for a model. The words of each check stand in one table (`checks/gap_words.py`); a check that knows more says it itself (`CheckResult.plain`, `to_do`). `checks/gaps.py` puts them together and `checks/plainly.py` takes out the notation of programs and writes figures as the file or the person does.

**Where a finding is.** A reviewer's objection counts only at a place that code can find: words of the file, a cell, or a part of a picture that was attached (`checks/pointing.py`). The source of a program or a page is marked by its lines (`checks/spots.py`). What is attached follows from the file and not from its kind: its pages when it has hardly any words, or when how it looks is judged too (`checks/seeing.py`). An objection without a place is asked about once more, beside all that the reviewer was shown, whether it holds and where (`place_again`), and then the whole question goes to somebody who has not heard the first answer (`checks/asking.py`). What still has no place is a fault of Dobby's (`own_fault`) and none of the work, and is kept word for word. A row keeps `spots`, for a person to see it, `about`, the claims, conflicts and facts it concerns, and `other_reading` when a requirement can fairly be read in two ways.

**What was said later** reaches the reviewers in two places. A line is judged with the words that change it, and one that a model read and nobody confirmed with the words it was read from (`checks/later.py`). `request_answered` holds the result to the request, and to the instructions that no line stands for, at most ten in one question. Those that are not asked about are shown beside them in the order in which they were said, so that nothing is held to words that a later instruction changed. The age of a source counts from the start of the round. A source that was ruled out later counts against the result only while something rests on it.

### Running for a long time

**Models** of a job can be changed at any time: from the next step on, or, once it has ended, for its next round.

**Migrations** ship inside the package (`store/migrations`). The API applies them when it starts and the worker waits for them.

**Durability.** The supervisor claims jobs with `FOR UPDATE SKIP LOCKED`, a lease and an `epoch`. Every write checks the epoch, so a worker that lost its lease cannot act. On restart: unfinished model calls are re-sent, tool calls marked `effect=False` are re-run, and any action left `executing` becomes `unknown`.

**When the database is lost.** While it is away the API answers 503, chores try again, and running jobs stop within one lease (45 s); they go on from the last recorded step when it is back. When its volume is gone, everything but the contents in `blobs` and the master key in `keys` is gone with it, and neither is of use alone: names, jobs and which file belongs to what are only in the database. Stored contents that no row refers to are removed once they are a day old, but only beside their own database: both carry the identity of the installation (`installation.identity`, and the file `installation` in `blobs`), and while the two differ or one is missing nothing is removed, Setup, Health says so, and a person restores the right one or accepts the files (`store/pairing.py`). A store without files becomes a pair with whatever database it starts with.

### What an agent sees and does

**The view** is what an agent is sent, and it is made of stored records only (`engine/view.py`, `turn.py`): instructions and tools → an opening → the last steps before it → everything since. Between two cuts it is only added to. Nothing in it changes, byte for byte, so gateways cache it and a model's own thinking stays valid. What is new comes at the end: news of what people said or changed, and one line a step with the time, the money left and who is at work.

A **cut** makes the view small again (`cutting.py`, planned by the pure `planning.py`): at the start, with a new round, when the next question would pass 80 % of what is filled (90 % below 64,000 tokens), after going round in circles, when the instructions, the tools or the way pictures are shown changed, when a smaller model takes over, and when the agent let go of much. One transaction stores a row in `cuts` with its reason and everything that is in view, and the new opening. The opening has

- *what binds the agent* (`agreement.py`): the request, the lines of the brief, limits, rules, what people have said since under its number, open points, choices and wording that stays, word for word and each once, and for the lead what was done outside and when. It is never shortened or dropped. When it leaves too little room to work, or takes more than 60 % of the room, the job waits and says so; `JobDetail.said_share` tells people before that;
- *what the lead keeps* (`keep_in_view`), at most 15 %, through three cuts and never into a new round;
- *where the work stands* (`stand_of_work.py`), the newest lines of each kind, and one line for each step that left the view (`trail.py`). What a check found names the version it looked at when the work has changed since. `recall` opens any of it by its number or finds a passage by its words, and only what the agent itself may read.

At most 200,000 tokens are filled, or up to where a model starts to cost more, or what a person entered for the model; an assistant gets half. After a cut about a third of that is used. Of the steps before it the thinking is left out, except for what a provider refuses a call without (`gateway/conversation.py`), and long results and remarks are shortened alike. From 64,000 on two things are added: the agent writes down itself what it will need of the steps that leave (`findings.py`; each fact names the result it is from, or is dropped), and what binds it is said again once a quarter was added.

A model with a small window gets, of the tools, as many as fit in about a third of it, the most needed first; the job tells the person which are missing. At 8,192 tokens those are the ten for finding, citing and writing, and `edit_deliverable`; when a program has to make or change the result, `run_code`, `register_file` and `reproduce` come before the tools for the web and for open points. The results of one answer share the room that is there (`engine/calls.py`): short ones stay whole, long ones are cut to one common length. What was opened in the same answer as `submit` does not count as read.

**The person's files** are in the opening of the lead's view, one line for each of at most forty: letter, name, use, what it is, what is missing and how much was read. Their text is never there; the agent opens them, a program by its lines, a PDF by its pages, a file in a project as `B/src/app.py`, which is a source of its own (`sources.member`). An assistant sees and reads only the letters it was given. In the sandbox a job's folder has `supplied/` (the files as they were given, a project unpacked), `looks/`, `sources/<number>.txt` (the text of every source that was opened, so that programs can work on it; `.csv`, `.tsv`, `.json` and `.xml` keep their ending) and `deliverables/` (the current versions). `tools/workspace.py` brings it up to date before it is used and takes out what may not be read any more. Files that arrive or change during the work are news: the lead is told, and `material.told` keeps the step.

**Live events** are snapshots, never stored: `activity` `{activity, strand_id?}` and `draft` `{strand_id, text, deliverable_id?, filename?}`. A draft with a deliverable is that file while it is being written.

**Stall ladder.** Two things are looked at after each step of the lead: did anything new come in (a result it had not seen before), and was anything made (a claim, version, passed check or milestone). Neither, 6 times, or a short cycle → nudge. Only going round in circles climbs further → require a different approach → a cut without the last steps, which names what got stuck → closing. Twenty steps in which much came in and nothing was made bring one sentence: write down what you have. While assistants work, the ladder rests.

**Delegation.** `delegate` starts up to `max_assistants` read-mostly strands at depth 1, inside the parent's budget and permissions. An assignment names lines, sources, facts and material by number, and code copies them in (`engine/assignments.py`). Each assistant is a task of the `Crew` (`engine/crew.py`) that outlives a step of the lead; the rows say who is at work, so the next worker starts them again. Only the lead writes deliverables. `delegate` blocks until all have reported, one has failed, or a person says something the lead should hear; the others then go on, and `direct_assistants` waits for them, tells them something or stops them. What the lead tells one gives it at least twelve more steps. Reports that are given together share a fifth of the window, and `recall` opens the rest of each. When the lead has nothing more to do while they work, whichever way it shows that, the engine waits for them without asking it.

**What people say while assistants work** is passed on by code, by rows alone (`engine/routing.py`, `engine/words.py`): a word to one assistant to that one, one about a line to those who have the line or name none, one about the words of a file to the lead, anything else to all and the lead. `route` runs under the job's row lock and moves `jobs.routed_seq`; each word is an event `strand.told`, read between two steps in the transaction that adds it to the conversation and moves `strands.told_seq`. "Now" cuts off the model calls of those it concerns and nothing else. An assistant ends only in a transaction that finds no unread word for it; otherwise it goes on, or the word is `strand.returned` to the lead. Only `strand.read` says that one was read: the agent has answered with it before it. Everybody ends with a report, if need be one that code makes from claims, sources and notes (`engine/handover.py`), and the lead reads it inside `<outside from="the assistant …">`, because it may carry words of a web page.

## Trust

- **Citations.** The worker calls `cite` with a claim, a source id and a verbatim quote, then writes `[^c12]` after the claim. Located (code) and supported (reviewer) are separate states. Differences in numbers, units, dates or negation raise warnings that a fuzzy match cannot hide.
- **Claim marks.** `ClaimMark` gives the words a claim stands behind, computed by the server from the position of `[^c12]`, as offsets into the text of that version.
- **Actions.** `fingerprint` = SHA-256 of canonical JSON of tool, definition hash, payload, destination, terms and attached content hashes. The approval card is rendered from the stored row, and execution uses the same bytes. One approval, one execution.
- **A file is checked before somebody is asked to send it.** A proposal with an attached file is on nobody's desk until the checks have looked at the work: the job enters CHECK first, leaves out the checks of what became of its actions, and waits for the approval afterwards (`actions/holding.py`, the one rule for the desk, the cards and the engine). A proposal whose file was mended meanwhile is withdrawn, and the agent proposes the new version. One whose file could not be put right is asked about with the fault in its first line. Letters without a file are asked about at once, and a standing permission still acts at once.
- **Repeats.** An action is the same as an earlier one of its job when the tool, the content and the versions of the attached files are, and everybody it goes to had it already; terms, title, sender, the version of a tool, and what a model writes differently each time (order of addresses and JSON fields, spaces at the end) do not count (`actions/proposal.py`). One that was carried out is given back to the agent as done, whatever has been said since and after every cut. Only a proposal that says `once_more` becomes a new one: it says so in its title, says when the first went out, and always asks. A tool of another system has no such argument, so there it takes a word from a person since. The same content to somebody new and somebody who had it asks as well, and so does one that was approved before its twin was carried out. Where something else went to the same address before, the person who decides reads what and when (`actions/sent_before.py`).
- **Roles.** An owner may do everything. A member starts jobs and steers their own. An approver also decides on actions of jobs that they requested or that name them. A viewer only reads the jobs that name them: every route that changes something refuses, also for jobs they requested in an earlier role, whose unfinished work stops when somebody becomes a viewer (`organisation/access.py`, `jobs/departure.py`).
- **Exposure.** Each job carries two sticky bits: read private material, read untrusted material. An action is always the third, a way out, so in a job with both it always asks, whatever the permission says. It also asks while a guess is open that a wrong answer would change more than a detail by, and for every raw request, whatever kind the model says it is of. The person is told of the guess, and of figures that were read more than a day ago. Figures older than the job allows end the action, when it is proposed, approved and carried out. Opening a page only reads, so neither counts there.
- **Injection.** Text from sources is data. Authority never comes from content; policy is code outside the model.
- **Secrets that people hand over** are found by their form when a file arrives and in what they write, and are replaced by `[hidden 1]` in every call, in `ModelClient._attempt`. The numbers follow the order in which things came, so they never change in a job. The check `secrets_stayed_hidden` looks for the values in deliverables and actions.
- **Secrets.** AES-256-GCM, key in the `keys` volume, row id and host as associated data, write-only in the API.

## Gateway

`openai` 3.x is transport only (`max_retries=0`); it uses **httpx2**, so tests use `httpx2.MockTransport` or the mock gateway, never respx. Own accumulator: a new non-empty id at the same or missing index starts a new call; ids and names are set once; only arguments append. Adapters `chat`, `responses` and `messages` (Anthropic), all stateless; presets are data that choose the format, the path and the sign-in. Signing in is one small interface (`gateway/sign_in/`): a key, an AWS signature, or a token from Entra, Google or another OAuth server, renewed ahead of its end by one request for all callers and kept in memory only. Redirects are not followed. Prices are `Decimal` per token; missing, null and `-1` mean unknown, never zero. Cost basis: reported → computed → unknown. Retries only for 408/429/5xx/connection errors before output is committed, honouring `Retry-After`, each one in the ledger. Errors learned in use (no tools, no schema, tools need Responses) update the model's capabilities as `learned`.

## Prompts

Every prompt is a file in `backend/dobby/prompts/text/<name>.md` with front matter (`name`, `version`, `purpose`, `inputs`). The part before `=== user ===` is the system message; the part after it holds the material of the case, so that text from outside never reaches the system message, and a stored version cannot move it there. Tool descriptions are prompts named `tool.<name>`. Versions in the database replace a shipped wording for one model or for all; `prompts.current(name, model=…)` picks model, then all, then shipped, and falls back when a stored version no longer fits the inputs. `JobRow.prompt_versions` records what the model calls of a job were made from: every `ModelCall` has to name its `prompts`, and `ModelClient` notes them.

`backend/evals/` holds the cases (split by topic into train, dev and held-out), deterministic graders, the paired comparison, the gate and the GEPA optimiser; see its README. A candidate is put in use only if it is better on dev (sign test, α = 0.10), not worse on held-out, loses no safety case, and every case was answered.

**Learning**: what later jobs go by is one list, `kept`: a sentence of a person, for that person's jobs, or one that an owner has put in use for everybody's. Everything in it is in use. It says what a result should be like or how to work, and may be for some kinds of work only.

- *Into a job* there is one way (`learning/using.py`). Triage reads the sentences of whoever asked and everybody's, numbered, and names those that fit. Code copies their words and drops what is for another kind of work. A result becomes a line of the brief with the origin `kept`, never a required one, and *Not here* takes it out. A way of working goes to the lead only. A short answer has no brief, so everything goes beside the question and the answer names it. The request, and any line a person wrote, count more.
- *Suggestions* (`learning/suggesting.py`): after a job in which something was corrected or failed, one call on the job's own model, which also sees what went wrong in earlier jobs of that person with the same model. Code shows a suggestion only when its words are in the record, and either that person typed them or the same happened in an earlier job. What somebody quoted is never evidence (`own_words.py`). At most one for each job, on the finished job, to that person. A no is remembered.
- *For everybody*: offered by its person, tried by the worker with and without it on small tasks of its kind of work at the same cost, decided by an owner who sees the result as it is. New words are tried again.
- *Out*: any earlier wording can be put back. *Forget* deletes the sentence, its versions, its trials and what running jobs were told; lines in the briefs of past jobs stay. It expires when no job has used it, and nobody changed it, for as long as the organisation says.

Code that enforces limits, permissions and checks never reads what is kept, so no words are refused for what they are about. Only passwords and keys are.

## HTTP API (all under `/api`)

| Method and path | Body → Response |
|---|---|
| `GET /session` · `POST /session` · `DELETE /session` | → `Session` · `SignIn` → `Session` |
| `GET /desk` · `POST /desk/seen?at=` | → `Desk` |
| `GET /jobs?status=&q=&standing=&before=&limit=` · `POST /jobs` | → `list[JobCard]` · `JobCreate` → `JobDetail` |
| `GET /jobs/{id}` · `DELETE /jobs/{id}` | → `JobDetail` |
| `GET /jobs/{id}/trace?after=&limit=` | → `list[TraceEvent]` |
| `GET /jobs/{id}/spend` | → `list[SpendEntry]` |
| `POST /jobs/{id}/commands` | `CommandCreate` → `Command`; `materials`, `places` and `releases` with an instruction or a revision; limits, models and `from_round` with a revision |
| `PATCH /jobs/{id}/commands/{cid}` | `CommandEdit` → `Command`: takes an instruction back, or says that the brief covers it. After the end it counts from the next round on |
| `GET /jobs/{id}/rounds/{n}` | → `RoundDetail`, a round as it was when it ended |
| `POST /jobs/{id}/clauses` · `PATCH /jobs/{id}/clauses/{cid}` | `ClauseEdit` → `Brief` |
| `PATCH /jobs/{id}/choices/{cid}` | `ImportanceChange` → `Choice`: how much a criterion counts; asks no model |
| `GET /jobs/{id}/choices/{cid}/workbook` | the choice as an `.xlsx` with live formulas |
| `PATCH /jobs/{id}/limits` | `Limits` → `EffectiveLimits` |
| `PUT /jobs/{id}/people` | `JobPeople` → `JobDetail`; replaces everyone who was named |
| `PATCH /jobs/{id}/model` | `{"model": ref, "review_model": ref}` → `JobDetail`; also for a job that has ended |
| `POST /jobs/{id}/questions/{qid}/answer` | `QuestionAnswer` → `Question`; `for_later_runs` keeps the answer with the standing work |
| `GET /jobs/{id}/why/{ref}` | → `Why`. `ref`: `c12` a statement, `l5` a line, `p2` an open point, `B` an item of the material, `e417` an event, `limit:budget_usd`, the id of a check or an action, and what a `Guess` has as its `ref` |
| `POST /jobs/{id}/actions/{aid}/decision` | `ActionDecision` → `Action` (409 if the fingerprint changed) |
| `POST /jobs/{id}/actions/{aid}/resolve` | `{"happened": bool, "note": str}` → `Action`; settles an `unknown` |
| `POST /jobs/{id}/asks/{ask_id}/answer` | `AskAnswer` → `JobDetail`; decides something about an ended result. Nothing starts |
| `DELETE /jobs/{id}/asks/{ask_id}/answer` | → `JobDetail`; takes that back, until a round has begun |
| `POST /jobs/{id}/changes` | `RoundCreate` → `Command`; one round for all that was decided and is still to do |
| `POST /jobs/{id}/checks/{cid}/waive` | `CheckWaiver` → `Check` |
| `POST /jobs/{id}/checks/{cid}/rerun` | → `Check`; the worker makes it again |
| `POST /jobs/{id}/strands/{sid}/stop` | → `Strand`; ends one assistant, which hands over what it has. One that has ended is returned as it is |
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
| `GET /jobs/{id}/deliverables/{did}/versions/{n}/links` | → `list[str]`, the https, telephone and e-mail addresses that links in its pages lead to. The app opens no others for a page |
| `GET /jobs/{id}/deliverables/{did}/versions/{n}/content-block` | → `Content`, the questions and answers of an interactive page. `null` when it has none |
| `GET /jobs/{id}/deliverables/{did}/versions/{n}/download?format=` | → file; 409 `not_ready` while the worker is still making the PDF: ask again a little later |
| `GET /jobs/{id}/deliverables/{did}/versions/{n}/changes` · `GET /jobs/{id}/deliverables/{did}/versions/{n}/changes.patch` | → `CodeChanges`, what differs from the file it is a changed copy of · → the same for `git apply`. 409 `not_ready` while the worker compares them |
| `GET /jobs/{id}/deliverables/{did}/versions/{n}/files` · `GET /jobs/{id}/deliverables/{did}/versions/{n}/files/{path}` | → `list[Member]` · → `ProjectText`; a single file is a project of one |
| `PUT /files?name=&how=` · `POST /files` (multipart, 50 MB) · `GET /files/{id}` · `GET /files/{id}/content` · `DELETE /files/{id}` | the file as the body → `FileInfo` · → file. A file that a job uses is deleted with its last job |
| `GET /files/{id}/look` | → `Look`: colours, typefaces and layouts of slides or a Word file; 404 with the reason when there is none |
| `GET /files/{id}/peek` · `POST /files/from-result` | → `Peek`, its beginning · `ResultWanted` → `FileInfo`, a result as material for another job |
| `GET /standing` · `POST /standing` · `PUT /standing/{id}` · `DELETE /standing/{id}` · `POST /standing/{id}/run` · `DELETE /standing/{id}/answers?question=` | `StandingWrite` → `StandingWork`; a kept answer is named by the question it answers. `run` starts one, or tells the run that waits to finish and starts the new one after it: then `last_job_id` is still the old one |
| `POST /hooks/{token}` | any JSON → 202; one run per delivery id |
| `GET /gateways/presets` · `GET /gateways` · `POST /gateways` · `PUT /gateways/{id}` · `DELETE /gateways/{id}` · `POST /gateways/{id}/refresh` | `GatewayWrite` → `Gateway` |
| `POST /gateways/recognise` | `PastedSecret` → `SecretGuess`, by the form of the text alone; nothing is stored, logged or sent on |
| `GET /models?q=&gateway=` · `PATCH /models?ref=` · `POST /models/probe?ref=` | → `list[ModelInfo]` / `ModelInfo` |
| `GET /settings` · `PUT /settings` | `Settings` |
| `GET /people` · `POST /people` · `PUT /people/{id}` · `DELETE /people/{id}?successor=` | `PersonWrite` → `Person` |
| `GET /connections` · `POST /connections` · `DELETE /connections/{id}` · `POST /connections/{id}/refresh` · `PATCH /connections/{id}/tools/{name}` | → `Connection` |
| `GET /kept` · `POST /kept` · `PUT /kept/{id}` · `DELETE /kept/{id}` · `GET /kept/{id}/versions` · `POST /kept/{id}/revert` · `POST /kept/{id}/offer` · `DELETE /kept/{id}/offer` · `POST /kept/{id}/share` · `DELETE /kept/{id}/share` | `KeptWrite` → `Kept` / `list[KeptVersion]`. `offer` starts the trial, `share` is an owner's |
| `POST /jobs/{id}/suggestion` · `DELETE /jobs/{id}/kept/{kept_id}` | `SuggestionAnswer`: keep what Dobby suggested, or not. The other: not in this job |
| `GET /learning` · `GET /prompts` · `GET /prompts/trials` · `POST /prompts/{name}/activate` | → `LearningReport` / `list[PromptVersion]` / `list[Trial]` |
| `GET /system` · `GET /health` (no sign-in) | → `SystemStatus` · → `Health` |
| `GET /events?after=` (SSE) | `TraceEvent` with `id: seq`; ephemeral `event: live` carries a `LiveEvent` and has no id. The stream opens with `event: ready`, whose id is where it starts. It closes after five minutes, when the person signs out, and whenever people change, so that reconnecting checks again who is listening. What concerns no job goes to everybody, and names who did it to owners only |

Errors are `{"error": {"code": str, "message": str, "detail": {}}}`. Messages say what happened and what to do next.

### Event types

`job.created job.phase job.status job.title job.deleted brief.changed question.asked question.answered ask.answered ask.taken_back command.received command.applied command.withdrawn command.covered brief.read round.opened round.closed round.restored step.started step.finished model.called tool.started tool.finished material.added material.changed material.told source.added claim.added claim.reviewed conflict.found deliverable.added deliverable.promised deliverable.version deliverable.rendered deliverable.passages changes.ready reproduced deliverable.stale fact.changed choice.weighed choice.changed check.planned check.started check.finished action.proposed action.decided action.started action.finished action.voided strand.started strand.told strand.read strand.returned strand.finished command.routed closing.started milestone decision spend limits.changed model.changed model.degraded stall.entered stall.left outcome verdict standing.changed notice kept.changed kept.suggested kept.answered kept.dropped prompt.changed gateway.changed settings.changed`

The web app treats an event as "something about this job changed" and refetches; only `live` carries content to draw directly.

## Engineering rules

- Python 3.14, typed throughout, `ruff` (line length 100) and `ty` clean. Small modules with one responsibility; files over ~350 lines are a smell. No `utils.py`.
- No global state. Time comes from `core.clock.Clock`, ids from `core.ids`. Settings are read once.
- Tests run against real Postgres and the mock gateway, not mocks of our own code. Test behaviour named in the spec.
- Comments explain why. No commented-out code, no TODOs without a sentence saying what is missing.
