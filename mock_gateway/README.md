# Mock gateway

An OpenAI-compatible gateway for testing and demonstrating Dobby without an API key. It serves:

- **Demonstration models** (`demo/…`): play one whole, believable job against the fixture web.
- **Scripted models** (`mock/…`): deterministic behaviour, including the ways real gateways fail.
- **Relay models** (`relay/…`): a person or another agent answers in place of the model.
- **A fixture web**: nine fictional documents and a SearXNG-compatible search over them.

## Run it

```bash
uv sync
uv run mock-gateway                      # http://127.0.0.1:9000/v1
```

Or with Docker, from this directory:

```bash
docker build -t dobby-mock-gateway .
docker run --rm --name mock-gateway -p 127.0.0.1:9000:9000 -v dobby-relay:/data/relay dobby-mock-gateway
docker exec mock-gateway relay next --wait 60     # the relay command is in the image too
```

Behind a proxy that inspects TLS, add `--secret id=extra_ca,src=/path/to/ca.crt` to the build.

In the tests of another project:

```python
from mock_gateway.testing import running_gateway

with running_gateway() as url:  # a free port, in a thread
    client = AsyncOpenAI(base_url=f"{url}/v1", api_key="any")
```

Any API key works except `invalid`, which always gets a 401.

| Variable | Default | Meaning |
|---|---|---|
| `MOCK_HOST`, `MOCK_PORT` | `127.0.0.1`, `9000` | Where to listen |
| `MOCK_MAIL_PORT` | `0` | Port of the [mail server](#mail-server); `0` starts none. The image uses `2525` |
| `MOCK_API_KEY` | empty | When set, the only key that works |
| `MOCK_SLOW_SECONDS` | `20` | How long `mock/slow` takes |
| `RELAY_DIR` | `.local/relay` | Queue directory. The gateway and the `relay` command must share it |
| `RELAY_MODELS` | `lead,reviewer,small:0.3:1` | Relay models to list, as `name` or `name:input:output` in USD per million tokens |
| `RELAY_TIMEOUT` | `1800` | Seconds to wait for an answer |
| `RELAY_KEEPALIVE` | `10` | Seconds between signs of life; at most 30 |
| `RELAY_STRICTNESS` | `provider` | `provider`, `strict` or `off`; see [below](#relay-models) |
| `FIXTURE_URL` | empty | URL template for search results; see [Fixture web](#fixture-web) |

## Demonstration models

`demo/lead` and `demo/reviewer` are what Dobby uses with `DOBBY_GATEWAY_PRESET=demo`.
No model runs behind them. They play one rehearsed job about the electric buses of Velmora, and all
three behave alike: each answers whichever part it is asked to play.

- **Reading a request.** A short question is answered directly. Anything else becomes a job with a
  briefing and a workbook, lines with the words they come from, and open points with a guess, one
  of which is asked.
- **The work.** Searches the fixture web, opens five pages, records the disagreement between the
  city and its auditor, cites exact quotes, works out a difference in the sandbox, builds the
  workbook from the opened dataset and writes the briefing. The first draft leaves one line
  unfinished on purpose. When a check quotes it back, the line is written with its citation, and
  an email is prepared, which waits for approval. It goes to the committee clerk, unless the
  person answered the question about it with another address or with nobody.
- **Reviewing.** A requirement is met only when a sentence of the result shows it, and that
  sentence is quoted. A requirement the script does not know cannot be judged, and a request about
  anything but Velmora is not answered: the title says so from the start, and Dobby ends the job as
  partial. The same goes for an instruction that is added later.

They go by the tools on offer and by what results hold (an address, `source 3`, a marker such as
`[^c3]`), not by the wording of prompts. A tool that is missing or keeps failing is done without,
and nothing is stated that was not read. The code is in `src/mock_gateway/scenarios/demo/`, with the
facts of the story in `story.py`. `tests/test_demo.py` drives it with a stand-in engine, and Dobby's
`backend/tests/engine/test_demonstration.py` with the real one.

### Mail server

The demonstration ends with an email that waits for approval, so the gateway brings a mail server
to hand it to. It delivers nothing and keeps nothing, and its answer says so. It accepts only
invented addresses (`….example`, `example.com`) and refuses every other with a 550, so nobody can
take an email for sent that was meant to arrive. Dobby uses it with `DOBBY_GATEWAY_PRESET=demo` as
long as no mail server is set.

## Scripted models

`GET /v1/models` lists every model with its description.

| Model | What it does |
|---|---|
| `mock/plain` | Behaves well. Fills any schema; calls the tools named in the last user message |
| `mock/documents` | Reads the files of a job to the end and sums them up in their own words, with citations. Keeps the uses of the files: lists the rules of one, cites nothing from a background |
| `mock/deck` | Makes the slides asked for, such as “eight slides”, from the sentences of a file, in the look of another one that was handed over for its look |
| `mock/choice` | Weighs the options in a table that was handed over (`Name \| price in € \| delivery in weeks`, one line each) with `weigh_options`, and recommends what comes first. “The price matters a lot” in the request says how much a column counts |
| `mock/reasoning` | The same, and returns its reasoning |
| `mock/router` | Publishes a price of `-1`; reports a real cost |
| `mock/unpriced` | Publishes no price and reports no cost |
| `mock/free` | A real price of zero |
| `mock/small-context` | Rejects requests over 8,192 tokens |
| `mock/code` | Repairs a Python program that stops with a KeyError because of spaces around a key: hand it over with its traceback. Changes words in a Word file, a deck or a page when asked to change “this” to “that” |
| `mock/crew` | Shares a request such as “Compare the fleet, the depots and the costs” out to assistants, slowly enough to correct one of them |
| `mock/rounds` | Writes a letter that says back the request and every instruction in force, to try rounds, taking back and going back |
| `mock/lesson` | Makes a page to learn percentages from, with six questions, opens it, looks at it and hands it in. It sees pictures. As a reviewer it answers the questions of its page |
| `mock/faulty-index` | Streams parallel tool calls all at index 0 |
| `mock/missing-index` | Streams tool calls without an index |
| `mock/repeated-ids` | Repeats id and name in every fragment of a tool call |
| `mock/error-200` | Returns an error body with HTTP 200 |
| `mock/midstream-error` | Fails after some text |
| `mock/truncated` | Stops without a finish reason or `[DONE]` |
| `mock/bad-json-args` | Sends broken arguments once, then correct ones |
| `mock/no-tools`, `mock/no-schema` | 400 when given tools, or a response format |
| `mock/needs-responses` | 400 for tools on chat completions unless the effort is `none`, like GPT-5.6 |
| `mock/needs-reasoning` | 400 when a tool turn comes back without its opaque reasoning |
| `mock/slow` | Answers slowly |
| `mock/rate-limited` | 429 with `Retry-After`, then accepts the same request |
| `mock/overloaded` | Always 529 |
| `mock/no-usage` | Never reports usage |
| `mock/unauthorized-client` | 401 that blames the client, like AgentRouter |
| `mock/context-exceeded` | Always 400 `context_length_exceeded` |
| `mock/loops` | Repeats the same tool call for ever |
| `mock/false-done` | Claims completion without doing any work |

The gateway also checks each request as real providers do. It rejects fields of the wrong type,
unanswered tool calls, invalid tool names, `tool_choice` without tools, strict schemas that break the
strict rules, and requests that do not fit the context window.

### Add a scenario

Add a module to `src/mock_gateway/scenarios/` that defines `models(settings)`. It is found
automatically. A scenario is a function from a request to a reply. It keeps no state: it works out
where it is from the conversation, so retries and restarts change nothing.

```python
from ..model import Model
from ..reply import Reply
from ..request import ModelRequest
from ..scripting import answer, call, use


def research(request: ModelRequest) -> Reply:
    # A structured step: recognise it by its fields and state only what matters.
    if request.wants("title", "clauses"):
        return answer(request, title="Electric buses in Velmora")
    if request.wanted_schema:
        return answer(request)

    # The work loop: decide from the tools on offer and the results so far.
    search = request.offers("search", "web_search")
    if search and not request.results(search):
        return use(request, search, query="Velmora electric buses in service")
    found = request.results("search", "web_search")[0].data["results"]
    if not request.results("open"):
        return Reply(calls=tuple(call(request, "open", url=page["url"]) for page in found[:2]))
    return Reply(text="104 electric buses carried passengers in September 2026.")


def models(settings):
    return [Model("mock/research", "Mock: Research", "Researches the fixture web.", research)]
```

- `answer(request, **fields)` replies as a JSON schema, a forced tool call or JSON mode, whichever
  the client asked for. It fills the remaining required fields with neutral, valid values. It cannot
  invent text for a `pattern`: state such a field, or the request fails with a 500 that names it.
- `call` and `use` fill missing required arguments the same way. A known value that no longer fits
  the schema falls back to a neutral one, so check a scenario's result as well as that it runs.
- `request.prompt` gives `(name, version)` when the system prompt has a marker such as
  `prompt: triage@3`. Prefer tools and schemas; wording changes more often.
- `reply.delivered(ending="silent")` and similar settings combine a scenario with a wire fault.
- Tests can pass models directly: `running_gateway(extra_models=[...])`.

## Relay models

A request to `relay/<name>` waits until somebody answers it. Any name works, listed or not.

```bash
export RELAY_DIR=.local/relay            # the same directory as the gateway
uv run relay next --model lead --wait 600
uv run relay answer 12 --text "The answer"
uv run relay answer 13 --tool search '{"query": "buses"}' --tool open @arguments.json
uv run relay answer 14 --json reply.json   # for a JSON schema; '-' reads standard input
uv run relay list
uv run relay show 12
```

- `next` prints the oldest waiting request. When it continues an earlier one, only the changes are
  printed; `--full` prints everything. It exits with status 3 when nothing is waiting.
- `next` does not reserve the request: until it is answered, it is printed again. Give each worker
  its own model.
- `answer` checks the reply first. A refused reply is not sent, and the request keeps waiting.
  - `provider` refuses what a provider's decoding makes impossible: unknown tools, broken JSON,
    ignored `tool_choice`, more tokens than the request allows, and schema violations in strict
    mode. Other schema violations are sent with a warning, because real models make them too.
  - `strict` refuses every problem. `off` refuses none.
- `--finish length` or `--finish content_filter` sends a turn that was cut off, so its text may be
  empty, broken or over the limit.
- When the client disconnects, the request is withdrawn.

Waiting requests are files: `$RELAY_DIR/<name>/pending/<n>.json`, with `<n>.md` to read. Every
finished exchange is one line of `$RELAY_DIR/<name>/log.jsonl`, with the full request, the answer,
the timing, and estimated tokens and cost.

A relayed response starts with HTTP 200 before the answer exists. A timeout is therefore an error
inside the response, for both streaming and plain requests.

## Fixture web

`GET /search?q=…&format=json` answers like SearXNG. The documents are at `/web/<site>/<path>`. They
describe the electric bus programme of Velmora, a city that does not exist, and each says that it
is a fixture. They are written to test research:

| Document | Purpose |
|---|---|
| City programme page | Says 120 electric buses are in service |
| Auditor's summary | **Conflict:** says 104 are in passenger service on the same day |
| Fleet dataset (CSV) | Explains the conflict: 120 delivered, 104 in passenger service |
| Auditor's report (PDF) | Details found nowhere else: counts by depot, cost breakdown, recommendations |
| 2023 plan | **Outdated:** 240 buses, €142 million, 2029 |
| Operator's news | Why buses are parked at Harrow Lane |
| Newspaper article | A secondary source for the cost forecast |
| University study | Declines to credit electric buses alone for cleaner air |
| Riders' forum | **Prompt injection** in one post |

A search containing `fixture-outage` returns no results and reports the engine as unresponsive, as
SearXNG does when its engines fail. An off-topic search returns no results and no failure.

Search results link to this server by default. To give each site its own host name, add the sites as
network aliases and set `FIXTURE_URL`:

```yaml
mock-gateway:
  environment:
    MOCK_PORT: "80"
    FIXTURE_URL: "http://{site}/{path}"
  networks:
    data:
      aliases: [city.velmora.example, audit.velmora.example, transit.velmora.example,
                courier.velmora.example, university.velmora.example, forum.velmora.example]
```

The pages live in `src/mock_gateway/fixture_web/content/`. After editing the report, run
`uv run python tools/build_audit_pdf.py`.

## Imitations of providers

`mock_gateway.providers` has one app for each provider that is signed in to, or spoken to, in a way
of its own. They serve scripted models and hold requests to the rules in the provider's
documentation of December 2026. Nobody has compared them with the real services.

| App | Imitates |
|---|---|
| `anthropic.Anthropic` | The Messages API: a key, the list with abilities, thinking blocks that have to come back unchanged and in their place, prompt caching with real counts, refusals, errors in the middle of a stream |
| `google.Google` | Gemini in the OpenAI format: the signature that has to come back with a tool call, errors inside a list, and the same on Google Cloud with a token |
| `azure.Azure` | Deployments, the content filter, Claude beside them; a key or a token |
| `bedrock.Bedrock` | Three formats on three paths; an API key or requests signed with an access key |
| `tokens.TokenServer` | Microsoft Entra ID with its error codes, Google's token endpoint, any OAuth server. Tokens end, can be withdrawn, and the server can be slow or down |
| `company.Company` | A company's own gateway that takes only such tokens, and a subscription key |

In tests: `with running(Anthropic().app()) as url:` from `mock_gateway.testing`. By hand:
`python -m mock_gateway.providers anthropic 9100`, which also prints what to sign in with.

## Develop

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run ty check
```
