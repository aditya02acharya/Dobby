# Dobby

Dobby is a desk of jobs, not a chat. You hand it a piece of work; it agrees with you what a good
result is, does the work with a language model of your choice inside limits of money, time and
permission that you set, and asks before anything leaves your computer. A job is called complete
only when checks that the model cannot talk its way past have passed, and every statement in the
result links to the passage that supports it.

It runs on your own computer with Docker, and works with any gateway that speaks the OpenAI API.

- [What you need](#what-you-need)
- [Quick start](#quick-start)
- [Trying it without a key](#trying-it-without-a-key)
- [Settings](#settings)
- [Connecting a gateway](#connecting-a-gateway)
- [Choosing models](#choosing-models)
- [Web search](#web-search)
- [Data and privacy](#data-and-privacy)
- [Backup, restore and upgrade](#backup-restore-and-upgrade)
- [Behind a company proxy](#behind-a-company-proxy)
- [When something is wrong](#when-something-is-wrong)
- [How prompts are measured and improved](#how-prompts-are-measured-and-improved)
- [Working on Dobby](#working-on-dobby)
- [What has and has not been tested](#what-has-and-has-not-been-tested)

More: [how it is built](docs/ARCHITECTURE.md), [running it](docs/OPERATIONS.md),
[security](docs/SECURITY.md), [what it is meant to do](docs/SPEC.md).

## What you need

| | |
|---|---|
| Docker | Docker Desktop 4.60 or later is recommended. Docker Engine 28, with the Compose that comes with it, is the least that can work: the sandbox's network uses a setting that came with Engine 28. Version 4.60 is the first reported to let the sandbox keep jobs apart with Landlock; see [isolation](#the-health-page-says-that-isolation-is-reduced). |
| Memory | Give Docker at least 6 GB. Dobby idles at about 0.7 GB. The sandbox, which runs code and opens office files, may take up to 3 GB (`DOBBY_SANDBOX_MEMORY`). |
| Disk | About 5 GB for the images, of which the sandbox is 3.5 GB (it holds LibreOffice and Chromium). Allow 10 GB, because building them needs room too. |
| A gateway | A key for a service such as OpenRouter, or a model server on your own machine. Without either, see [Trying it without a key](#trying-it-without-a-key). |

The first start builds four images and downloads two. This needs the internet and takes a while,
mostly for the sandbox. How long it takes on a fresh machine has not been measured.

## Quick start

1. Copy the settings file. In the folder of this repository:

   ```sh
   cp .env.example .env          # Windows: copy .env.example .env
   ```

2. Open `.env` and say which gateway and model to use. With an OpenRouter key:

   ```sh
   OPENROUTER_API_KEY=sk-or-…
   DOBBY_MODEL=vendor/model-name
   ```

   With any other gateway:

   ```sh
   DOBBY_GATEWAY_URL=https://gateway.example/v1
   DOBBY_GATEWAY_KEY=…
   DOBBY_MODEL=model-name
   ```

   `DOBBY_MODEL` is the model's name exactly as the gateway lists it. For a server on the same
   computer the address is `http://host.docker.internal:PORT/v1`, never `localhost`; see
   [Connecting a gateway](#connecting-a-gateway).

3. Start it:

   ```sh
   docker compose up -d
   ```

4. Open <http://localhost:8080>.

You can also leave `.env` as it is. Dobby then starts with a page that asks for a service, a key
and a model.

**Signing in.** At first there is nothing to sign in with. Whoever can open the page is the owner,
a person called "Owner", and only this computer can open the page. Before you let anyone else
reach it, give every person a passcode under Setup, People. From the moment one person has a
passcode, everybody signs in. Then see `DOBBY_BIND` and `DOBBY_ALLOWED_HOSTS` below.

To stop it: `docker compose down`. Your work is kept. `docker compose down -v` deletes all of it.

## Trying it without a key

A demonstration gateway is included. **No model runs in it.** Its "models" are scripts: `demo/lead`,
`demo/reviewer` and `demo/small` play one rehearsed job about the electric buses of Velmora, a
city that does not exist, against nine invented documents. It shows how the desk, a job, its
evidence, its checks and its outcome look. It says nothing about how well Dobby works with a real
model.

In `.env`:

```sh
DOBBY_GATEWAY_PRESET=demo
```

Then:

```sh
docker compose --profile demo up -d
```

Open <http://localhost:8080> and give it a job: "How many electric buses are in passenger service
in Velmora? Write a short note with sources." Here it ended after about half a minute as
"Complete: every check passed", with the title "Electric buses in Velmora (demonstration)". While
the demonstration is on, every page says so.

Without that line in `.env`, the first page offers a button, "Try the demonstration", as long as
you started Dobby with `--profile demo`.

Things to know:

- The scripts know this one subject. A request about anything else ends as "partial", and the job
  says why.
- The gateway also lists `mock/…` models, which imitate one fault of real gateways each and are
  there for testing, and `relay/…` models, which wait for up to half an hour for a person to type
  the answer. Leave them alone.
- To go on with a real gateway, add it under Setup, Gateways and choose its model under Setup,
  Models. The demonstration's models then leave the settings. To leave no trace of it at all,
  start again with `docker compose down -v`.

## Settings

Everything in `.env` is optional. Lists are written as JSON: `["a.example", "b.example"]`.
After changing `.env`, run `docker compose up -d` again.

| Setting | Default | Meaning |
|---|---|---|
| `OPENROUTER_API_KEY` | none | An OpenRouter key. Sets up OpenRouter as a gateway on the first start. |
| `DOBBY_GATEWAY_PRESET` | `custom` | Which kind of gateway `DOBBY_GATEWAY_URL` is: `openrouter`, `agentrouter`, `litellm`, `vercel`, `openai`, `groq`, `together`, `ollama`, `lmstudio`, `vllm`, `custom` or `demo`. A preset other than `custom` needs no address when the usual one is right. |
| `DOBBY_GATEWAY_URL` | none | The gateway's address, ending in `/v1` as a rule. Dobby also accepts the address of the chat endpoint and trims it. |
| `DOBBY_GATEWAY_KEY` | none | The key for that gateway. Leave it empty for a server that wants none. |
| `DOBBY_MODEL` | none | The model to start with, as the gateway names it. Used only while no default model has been chosen. |
| `TAVILY_API_KEY`, `EXA_API_KEY`, `BRAVE_API_KEY` | none | Keys for web search. Any of them is asked before the bundled search. |
| `DOBBY_SMTP_HOST` | none | Mail server. Without it and `DOBBY_SMTP_FROM`, Dobby writes emails but cannot send them. |
| `DOBBY_SMTP_PORT` | `587` | Port 465 is encrypted from the start. |
| `DOBBY_SMTP_USERNAME`, `DOBBY_SMTP_PASSWORD` | none | Leave empty for a server that asks for none. |
| `DOBBY_SMTP_FROM` | none | The address messages are sent from. |
| `DOBBY_SMTP_STARTTLS` | `true` | Switch to an encrypted connection first, on every port but 465. |
| `DOBBY_OWN_DOMAINS` | `[]` | Your organisation's domains. Approvals then say when something leaves it. |
| `DOBBY_PORT` | `8080` | The port on your computer. |
| `DOBBY_BIND` | `127.0.0.1` | Who can reach that port. `0.0.0.0` lets other machines in: set passcodes first. |
| `DOBBY_ALLOWED_HOSTS` | `[]` | Names other than `localhost` by which people open Dobby, such as `["dobby.local"]`. Requests under any other name are refused. |
| `DOBBY_ALLOWED_PRIVATE_HOSTS` | `[]` | Hosts in your own network that jobs may read, such as `["wiki.internal"]` or `[".corp.example"]`. All other private addresses are refused. |
| `HTTPS_PROXY`, `HTTP_PROXY` | none | A company proxy for what Dobby reads outside. Also taken from your shell. |
| `NO_PROXY` | none | More hosts to reach without the proxy, separated by commas. Dobby's own parts are always exempt. |
| `DOBBY_DB_PASSWORD` | `dobby` | Password of the database, which only Dobby's own services can reach. Set it before the first start; to change it later, see [OPERATIONS.md](docs/OPERATIONS.md#changing-the-database-password). Use letters, digits, `-` and `_` only: it becomes part of an address. |
| `DOBBY_SANDBOX_MEMORY` | `3g` | The most memory the sandbox may use. |
| `DOBBY_SANDBOX_CPUS` | `2` | The most processor cores the sandbox may use. |

Not in `.env.example`, but read when set: `DOBBY_LOG_LEVEL` (`DEBUG`, `INFO`, `WARNING` or
`ERROR`; default `INFO`), and for `compose.proxy.yaml` `DOBBY_EXTRA_CA` and `DOBBY_BUILD_NETWORK`
(see [Behind a company proxy](#behind-a-company-proxy)).

A gateway named in `.env` is set up once, on the first start that sees it. After that it follows
the address and key in `.env` until somebody changes or removes it in the app; from then on the
app decides. Budgets, permissions, people and models are set in the app, under Setup.

## Connecting a gateway

A gateway is anything that answers `POST /chat/completions` in the manner of the OpenAI API.
Connect one in `.env`, or under Setup, Gateways, where each preset shows its note and warning.

Dobby runs in containers, so `localhost` in an address means the container itself. **A server on
the same computer is `http://host.docker.internal:PORT/v1`.** When you enter `localhost` anyway,
the error says which address to use. On Docker Desktop this reaches servers that listen on
`127.0.0.1`. With Docker Engine on Linux the server has to listen on all addresses (`0.0.0.0`).
Neither case has been tried here.

| Gateway | In `.env` | Traps |
|---|---|---|
| OpenRouter | `OPENROUTER_API_KEY=…` | Dobby asks with every request for providers that do not train on your data (`data_collection: deny`), so OpenRouter refuses a model that only other providers serve. See [Data and privacy](#data-and-privacy) before you change that. |
| AgentRouter | `DOBBY_GATEWAY_PRESET=agentrouter`<br>`DOBBY_GATEWAY_KEY=…` | See the warning below. It publishes no prices: enter them under Setup, Models, or a job with a firm budget will not start. |
| LiteLLM proxy | `DOBBY_GATEWAY_PRESET=litellm`<br>`DOBBY_GATEWAY_URL=http://host.docker.internal:4000/v1`<br>`DOBBY_GATEWAY_KEY=…` | Prices and abilities come from the model settings of your proxy. A model without a price there has none in Dobby. |
| Ollama | `DOBBY_GATEWAY_PRESET=ollama`<br>`DOBBY_GATEWAY_URL=http://host.docker.internal:11434/v1` | Ollama cuts long conversations without saying so. Start it with `OLLAMA_CONTEXT_LENGTH=32768` or more, and enter the same number for the model under Setup, Models. Models whose name ends in "cloud" run at Ollama and are not free. |
| LM Studio | `DOBBY_GATEWAY_PRESET=lmstudio`<br>`DOBBY_GATEWAY_URL=http://host.docker.internal:1234/v1` | Turn on the server in LM Studio, and let it serve on the network. |
| vLLM | `DOBBY_GATEWAY_PRESET=vllm`<br>`DOBBY_GATEWAY_URL=http://host.docker.internal:8000/v1` | For tools, start vLLM with `--enable-auto-tool-choice` and the tool parser of the model. |
| OpenAI, Groq, Together AI, Vercel AI Gateway | `DOBBY_GATEWAY_PRESET=openai` (or `groq`, `together`, `vercel`)<br>`DOBBY_GATEWAY_KEY=…` | OpenAI, Groq and Together publish no prices through their API. Dobby reads them from LiteLLM's public price list on GitHub: compare them with your contract. |
| Anything else | `DOBBY_GATEWAY_URL=https://host/v1`<br>`DOBBY_GATEWAY_KEY=…` | Dobby assumes nothing. If the gateway lists no prices, enter them under Setup, Models. If it lists no models, add the model by name there. |

For the three local servers the address line can be left out when the port is the usual one. With
the presets `ollama`, `lmstudio` and `vllm`, models cost nothing.

What applies to all of them:

- **Prices.** A job has a firm budget unless you say otherwise, and Dobby will not start a model
  call whose price it does not know. Enter the price under Setup, Models, or allow unknown prices
  in the job's limits.
- **Dobby says who it is.** Every request carries `User-Agent: Dobby/<version>`, and this cannot
  be changed.
- **The key is sent only to the host it was stored for.** Change the address and you enter the key
  again.

To try a gateway and its model before giving it work:

```sh
docker compose exec api python -m dobby.gateway.check
```

It uses the default model, or the one named with `--gateway` and `--model`, makes about six tiny
calls that the gateway charges for, and says in plain words what works. With a real key, this is
the first thing to run.

### AgentRouter

AgentRouter is reported to admit only programs it has approved. People report that other programs
get `401 "unauthorized client detected"` even with a valid key. Dobby recognises this answer and
says that the gateway refused Dobby, not your key, and that you can ask AgentRouter to admit Dobby
or use another gateway. Dobby never pretends to be another program to get in. Whether AgentRouter
admits Dobby today is not known: no call to it has been made.

## Choosing models

Under Setup, Models you choose up to three:

| | Does | When empty |
|---|---|---|
| Default | The work itself | No job can start |
| Review | Judges whether the sources support each statement, and reviews the result with a clean view | The default model |
| Small | Sorts requests and writes summaries | The default model |

Each job can also name its own model and review model. A second, different model for the review is
worth having: it does not share the first one's blind spots.

**What Dobby tests about a model.** "Test it" on a model's row asks about five short questions,
which the gateway charges for, and records what happened rather than what the gateway claims:

1. Does it answer a simple question at all?
2. Does it call one tool correctly when asked to?
3. Can it call several tools in one turn?
4. Can it fill in a form with fixed fields?
5. If it is said to see images: does it recognise a red square?

A model that fails the second or fourth, or has a small context window, gets the profile "more
guidance and smaller steps". It gets more help that way, never easier checks. What Dobby learns
while working, such as a model that refuses tools after all, is recorded in the same place. A
model that cannot call tools through the API is given them as text instead.

A model for this kind of work should call tools reliably and have a context window of some tens
of thousands of tokens. No real model has been run through Dobby yet, so there is no list of
models that do well.

## Web search

| Provider | Needs | Notes |
|---|---|---|
| Tavily | `TAVILY_API_KEY` | Asked first |
| Exa | `EXA_API_KEY` | Asked second |
| Brave | `BRAVE_API_KEY` | Asked third |
| SearXNG | nothing | Bundled, asked last. It asks Bing, Brave, DuckDuckGo and Google without a key. Such engines sometimes turn robots away; a search then says so. |

Providers are asked in that order until one finds something. "Found nothing" and "could not
search" are different results, and a job shows which it was. Setup, Health shows how each provider
is doing. Only the bundled search was started here, and it could not reach the internet from this
machine, so no provider has returned a real result yet.

## Data and privacy

Everything Dobby stores is in Docker volumes on your computer. It sends nothing to its makers.

**What leaves your computer**

| To | What |
|---|---|
| Your gateway | The request, the instructions, and whatever the model is given to read: passages of your files and of pages it opened. |
| Search providers | The search words. |
| Websites | Requests for pages a job reads. They carry a `User-Agent` that names Dobby as an AI agent reading for a person, and `robots.txt` is respected. |
| GitHub | One download of LiteLLM's public price list, when a gateway with the preset `openai`, `groq` or `together` is refreshed. Nothing of yours is in the request. |
| Mail servers, MCP servers, other websites | Only what you approved, or what your permissions allow without asking. As shipped, everything that changes, shares, publishes or spends asks first. |

Code that a job runs is in a sandbox with no internet and none of your keys.

**OpenRouter.** Dobby sends `provider: {"data_collection": "deny"}` with every request, so
OpenRouter uses only providers that do not train on what you send. Under Setup, Gateways you can add
"keep nothing after answering" (`zdr`). To lift the restriction you have to say so twice: in the
gateway's entry, and in the organisation's limits under Setup, Limits, which require it as shipped.
For other gateways Dobby cannot enforce this. It records what you stated about them, and each
gateway's entry says in words what is really done.

**Keys.** Keys of gateways, tokens of MCP servers and webhook tokens are stored in the database
encrypted with AES-256-GCM. The master key is a file in the `keys` volume. The API never returns
a key, only its last four characters. Keys in `.env` are also there in plain text, and search and
mail keys are only there. Passcodes are stored as scrypt hashes.

**Deleting**

- One job, with its files, sources and record: on the job's page. The organisation's limits can
  also delete finished jobs after a number of days.
- A gateway and its key: Setup, Gateways.
- Everything: `docker compose down -v`. Then delete `.env` if it holds keys.

## Backup, restore and upgrade

The database and two folders hold everything: the volumes `database`, `blobs` (files) and `keys`
(the master key). A database without its `keys` cannot open the stored credentials.

```sh
docker compose stop api worker
docker compose exec -T db pg_dump -U dobby -d dobby --format=custom > dobby-db.dump
docker compose run --rm --no-deps -T api tar -C /data -cf - blobs keys > dobby-files.tar
docker compose start api worker
```

Keep the two files and `.env` together, somewhere safe: they contain your keys. On Windows,
run these lines in `cmd` or Git Bash: older versions of PowerShell change binary data that passes
through `>`.

Restoring, moving to another machine, changing keys and passwords are in
[docs/OPERATIONS.md](docs/OPERATIONS.md). Backup and restore as written there were run once here,
on Linux.

**Upgrade.** Make a backup, get the new version of this repository, then:

```sh
docker compose up -d --build
```

The API brings the database up to date when it starts, and the worker waits for it. There is no
way back to an older version except restoring the backup.

## Behind a company proxy

Put the proxy in `.env` (`HTTPS_PROXY`, `HTTP_PROXY`). A proxy on the same computer is
`http://host.docker.internal:PORT`, and has to listen on more than `127.0.0.1`.

If the proxy inspects TLS, Docker needs its certificate to build the images, and Dobby needs it to
read through the proxy. Add to `.env`:

```sh
DOBBY_EXTRA_CA=/path/to/company-ca.pem
```

and use the second file with every command:

```sh
docker compose -f compose.yaml -f compose.proxy.yaml up -d --build
```

The certificate is used during the build and mounted while Dobby runs; it is not stored in an
image. `DOBBY_BUILD_NETWORK=host` is for a proxy that listens only on this computer's `127.0.0.1`,
which a build cannot reach otherwise.

Two more things:

- The bundled search does not read `HTTPS_PROXY`. Name the proxy in `searxng/settings.yml`, where
  a commented example shows how.
- `HTTPS_PROXY` in your shell is passed to the containers too. If it points to `127.0.0.1`, they
  cannot reach it: unset it for `docker compose`, or put the `host.docker.internal` form in `.env`.

The images were built here in this way, behind such a proxy.

## When something is wrong

Look first at Setup, Health, and at:

```sh
docker compose ps
docker compose logs --tail 100 api worker
```

Logs are one JSON object for each line. `DOBBY_LOG_LEVEL=DEBUG` in `.env` says more.

**The port is taken.** "port is already allocated": set `DOBBY_PORT` to another number and run
`docker compose up -d` again. No other port is opened on your computer.

**The page does not open.** `docker compose ps` should show `api`, `db`, `sandbox`, `searxng` and
`web` as healthy within a minute or two. `web` starts only when `api` is healthy, and `api` only
when `db` is. `curl http://localhost:8080/api/health` answers `{"ok":true,…}` when the API works.

**"Dobby does not answer to …".** You opened it by a name it does not know. Add the name to
`DOBBY_ALLOWED_HOSTS`. A reverse proxy in front of Dobby has to pass the `Host` header on
unchanged.

**The worker shows as unhealthy although jobs run.** Its health check starts a Python program,
which took 4 to 6 seconds on the busy machine this was written on, against a limit of 5. If
Setup, Health says the worker is fine, it is.

**A gateway does not answer.** Setup, Gateways shows what it said. The usual causes are `localhost`
in the address (use `host.docker.internal`), a local server that listens only on `127.0.0.1`, and
a shell proxy passed into the containers (see above).

**"The price of … is not known".** Enter the price under Setup, Models, or allow unknown prices
for the job.

### The Health page says that isolation is reduced

Programs that a job runs are always held by the sandbox container: no internet, no keys, no way
to Dobby's other services. On top of that, Landlock keeps each job to its own folder. Where the
kernel does not offer Landlock, the Health page says "Reduced", and two jobs that run at the same
moment could read each other's files. Docker Desktop is reported to offer Landlock from version
4.60, so update it. If you cannot, run one job at a time (Setup, Limits). On the Linux machine
this was written on, isolation was complete.

### Apple silicon

Every image is made from parts that exist for arm64, and nothing in the build names an
architecture. The arm64 images have never been built, so the first build on an Apple silicon Mac
is the first test of it.

### Windows

Use Docker Desktop with WSL 2. Nothing in the images is a shell script, so line endings should not
matter, but Dobby has not been started on Windows. If a message of the build mentions `\r`, line
endings are the cause after all: clone again after `git config --global core.autocrlf input`.

## How prompts are measured and improved

Every instruction Dobby gives a model is a file in `backend/dobby/prompts/text/`, with a version.
A wording is never changed because it reads better. It is changed when it measurably does better:

- **Cases.** `backend/evals/cases/` holds fictional cases for each prompt, split by topic into
  train, dev and held-out, so that a held-out case never resembles one a wording was written for.
  Graders are code, not a model's opinion.
- **Comparison.** Two wordings answer the same cases with the same model, and are compared case by
  case.
- **The optimiser.** `optimise` uses DSPy's GEPA: a writer model is shown what went wrong on a few
  train cases and proposes better instructions. It never sees dev or held-out cases.
- **The gate.** A candidate is put in use only if it is better on dev (one-sided sign test, 10 %),
  not worse on held-out, loses no safety case that went right, and every case was answered with
  both wordings.
- **For one model.** A wording that passes is stored for the model it was measured with. Other
  models keep the shipped wording.
- **Rollback.** `rollback` goes back to the shipped wording or to any earlier version. The same
  can be done in the app under Learning.

To run this against your own model, connect its gateway first. A model is written as the name of
the gateway in Dobby, a slash, and the model's own name:

```sh
docker compose run --rm evals list
docker compose run --rm evals run triage --model "OpenRouter/vendor/model-name" --split dev
docker compose run --rm evals optimise triage --model "OpenRouter/vendor/model-name" --calls 400
docker compose run --rm evals rollback triage --model "OpenRouter/vendor/model-name"
```

The first of these builds one more image. Every command stops at `--max-usd`, 5 dollars unless you
say otherwise, and what it spends appears in the ledger. Calls whose cost the gateway does not
report cannot be counted, so the limit does not hold for them. Results stay in the volume
`eval-results`. All commands and the way to measure without any gateway are in
[backend/evals/README.md](backend/evals/README.md).

Here, `list` and `run` were run in the container against the demonstration gateway. `optimise`,
`promote` and `rollback` were not run in the container.

## Working on Dobby

| Part | Folder | Check |
|---|---|---|
| API and worker (Python 3.14, uv) | `backend/` | `uv run pytest` · `uv run ruff check . && uv run ruff format --check . && uv run ty check` |
| Web app (React, TypeScript) | `frontend/` | `npm run check` · `npm run test:e2e` |
| Sandbox | `sandbox/` | `uv run pytest && uv run ty check` |
| Demonstration gateway | `mock_gateway/` | `uv run pytest` |

The backend's tests start and remove a Postgres container of their own. The web app's types come
from the backend's models: after changing `backend/dobby/contract/`, run `npm run codegen` in
`frontend/`. Each folder has a README with the rest, and [CONTRIBUTING.md](CONTRIBUTING.md) has
the rules.

## What has and has not been tested

Tested:

- Every package has its own tests, against a real Postgres and the demonstration gateway.
- The whole stack was started from a clean copy of this repository with `docker compose up -d`,
  with an empty `.env` and with a gateway named in `.env`, on Linux with Docker Engine 29.
  A demonstration job ran from request to outcome.
- Backup, restore into empty volumes, changing the master key and changing the database password,
  as written in [docs/OPERATIONS.md](docs/OPERATIONS.md).

Not tested:

- **No call to a real gateway has been made.** No key was available where Dobby was built.
  OpenRouter, AgentRouter, LiteLLM, Ollama, LM Studio and vLLM are supported from their
  documentation and from a scripted imitation of their faults, not from use.
- **Prompts have been measured only against stand-in models,** not against the model you will
  use. Expect to run the measurements above with your own model.
- **It has not run on Docker Desktop,** on macOS or on Windows.
- **The arm64 images have not been built.**
- A build without a proxy file has not been made: the machine it was built on has no other way
  out. Starting without the proxy file, from images built with it, works.
- Real web search, sending real email and real MCP servers.
- A first build from nothing: how long it takes, and how much it downloads.

There is no licence file yet. Until the owner adds one, the usual rules of copyright apply.
