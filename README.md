# Dobby

Dobby is a desk of jobs, not a chat. You hand it a piece of work; it agrees with you what a good
result is, does the work with a language model of your choice inside limits of money, time and
permission that you set, and asks before anything leaves your computer. A job is called complete
only when checks that the model cannot talk its way past have passed, and every statement in the
result links to the passage that supports it.

It runs on your own computer with Docker, and works with any gateway that speaks the OpenAI API.

- [What you need](#what-you-need)
- [Quick start](#quick-start)
- [What comes back](#what-comes-back)
- [Trying it without a key](#trying-it-without-a-key)
- [Settings](#settings)
- [Connecting a gateway](#connecting-a-gateway)
- [Choosing models](#choosing-models)
- [When Dobby asks](#when-dobby-asks)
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
| Disk | About 5 GB for the images, of which the sandbox is 3.2 GB (it holds LibreOffice and Chromium). Allow 10 GB, because building them needs room too. |
| A gateway | A key for a service such as OpenRouter, or a model server on your own machine. Without either, see [Trying it without a key](#trying-it-without-a-key). |

The first start builds three images and downloads two. This needs the internet and takes a while,
mostly for the sandbox. How long it takes on a fresh machine has not been measured. It begins with
"pull access denied for dobby-…": Docker looks for the images online before it builds them. This is
not an error.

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

   With a key of Anthropic, OpenAI, Google, Azure, AWS or others directly, see
   [Using a provider's own key](#using-a-providers-own-key).

   `DOBBY_MODEL` is the model's name exactly as the gateway lists it. For a server on the same
   computer the address is `http://host.docker.internal:PORT/v1`, never `localhost`; see
   [Connecting a gateway](#connecting-a-gateway).

3. Start it:

   ```sh
   docker compose up -d
   ```

4. Open <http://localhost:8080>. If the page does not answer yet, wait a few seconds.

You can also leave `.env` as it is. Dobby then starts with a page that asks for a service, a key
and a model.

Then, under Setup, Limits, look at what Dobby may spend. As shipped, a job may cost $5 and take
120 minutes of work, no job may be given more than $25, and everything together may cost $50 a day.
Set your time zone there too: until you do, a day ends at midnight UTC.

**Signing in.** At first there is nothing to sign in with. Whoever can open the page is the owner,
a person called "Owner", and only this computer can open the page. Before you let anyone else
reach it, give every person a passcode under Setup, People. From the moment one person has a
passcode, everybody signs in. Then see `DOBBY_BIND` and `DOBBY_ALLOWED_HOSTS` below.

To stop it: `docker compose down`. Your work is kept. `docker compose down -v` deletes it.

## What comes back

What serves the moment in which you use it. Many results are words alone. You can ask for another
form in the request, or later.

| | For example |
|---|---|
| Words | An answer, a report, a letter that is ready to copy |
| A page to use | A calculator for your own prices, a timer, a quiz. It is one file that needs no internet |
| A sheet for paper | A rota, labels, a checklist for the wall |
| A picture | A plan to scale, a drawing of how something works, a poster, a short film |
| A file for another program | A workbook, slides, a CSV, a route for a watch |

The model writes programs that make the pages and pictures in the sandbox, so no picture model is
needed. A model that is not known to be large makes no pages or drawings of its own: see
[Choosing models](#choosing-models).

## Trying it without a key

A demonstration gateway is included. **No model runs in it.** Its "models" are scripts: `demo/lead`
and `demo/reviewer` play one rehearsed job about the electric buses of Velmora, a city that does
not exist, against nine invented documents. It shows how the desk, a job, its
evidence, its checks and its outcome look. It says nothing about how well Dobby works with a real
model.

In `.env`:

```sh
DOBBY_GATEWAY_PRESET=demo
COMPOSE_PROFILES=demo
```

The second line makes `docker compose` include the demonstration in every command. Then:

```sh
docker compose up -d
```

Open <http://localhost:8080> and give it a job: "How many electric buses are in passenger service
in Velmora? Write a short note with sources."

It asks who should receive the briefing: agree to the clerk, who does not exist either. After a
minute or two it stops and asks you to approve the email. Read it and approve it: the mail server is
part of the demonstration and delivers to nobody. The job then ends as "Complete", with a briefing
and a workbook. While the demonstration is on, every page says so.

Things to know:

- The scripts know this one subject. Whatever you ask for, they do that job. For a request about
  anything else it ends as "partial", and the job says why.
- The amounts of money are as invented as the rest. Nothing is spent.
- The gateway also lists `mock/…` models, which imitate one fault of real gateways each and are
  there for testing, and `relay/…` models, which wait for up to half an hour for a person to type
  the answer. Leave them alone.
- To go on with a real gateway, run `docker compose down -v`, which deletes the demonstration with
  everything in it. Then clear the preset in `.env`, delete the line `COMPOSE_PROFILES=demo`, and
  follow the [quick start](#quick-start).
  To keep the jobs you made, leave out `-v`.

## Settings

Everything in `.env` is optional. After changing it, run `docker compose up -d` again. Three rules
of Docker Compose are easy to trip over:

- **Your shell wins.** A variable of the same name in the shell you start Dobby from, such as
  `OPENROUTER_API_KEY` or `HTTPS_PROXY`, is used instead of the line in `.env`.
- **Quote difficult values.** A key or password with `$`, `#` or a space in it goes in single
  quotes: `DOBBY_SMTP_PASSWORD='pa$word'`. Without them Compose changes it.
- **Lists are written as JSON:** `["a.example", "b.example"]`.

| Setting | Default | Meaning |
|---|---|---|
| `OPENROUTER_API_KEY` | none | An OpenRouter key. Sets up OpenRouter as a gateway on the first start. |
| `DOBBY_GATEWAY_PRESET` | `custom` | Which kind of gateway `DOBBY_GATEWAY_URL` is: `openrouter`, `agentrouter`, `litellm`, `vercel`, `groq`, `together`, `ollama`, `lmstudio`, `vllm`, `custom` or `demo`, or a provider: `anthropic`, `openai`, `gemini`, `azure`, `bedrock`, `bedrock-runtime`, `vertex`, `mistral`, `deepseek`, `xai`, `cerebras` or `fireworks`. A preset other than `custom` needs no address when the usual one is right. |
| `DOBBY_GATEWAY_URL` | none | The gateway's address, ending in `/v1` as a rule. Dobby also accepts the address of the chat endpoint and trims it. |
| `DOBBY_GATEWAY_KEY` | none | The key for that gateway. Leave it empty for a server that wants none. |
| `DOBBY_GATEWAY_REGION` | none | The AWS region, for `bedrock` and `bedrock-runtime`. |
| `DOBBY_GATEWAY_PROJECT`, `DOBBY_GATEWAY_LOCATION` | from the service account, `global` | Where `vertex` runs. |
| `DOBBY_GATEWAY_AUTH` | what the other lines mean | How to sign in: `key`, `aws`, `google`, `entra`, `oauth` or `none`. |
| `DOBBY_AWS_ACCESS_KEY_ID`, `DOBBY_AWS_SECRET_ACCESS_KEY`, `DOBBY_AWS_SESSION_TOKEN` | none | An IAM access key. The third belongs to temporary keys only. |
| `DOBBY_GOOGLE_SERVICE_ACCOUNT` | none | The JSON file of a service account, on one line and in single quotes. |
| `DOBBY_ENTRA_TENANT_ID`, `DOBBY_ENTRA_CLIENT_ID`, `DOBBY_ENTRA_CLIENT_SECRET`, `DOBBY_ENTRA_SCOPE` | none | See [Microsoft Entra ID](#signing-in-with-microsoft-entra-id). |
| `DOBBY_ENTRA_CLOUD` | `public` | Or `us_government` or `china`. |
| `DOBBY_OAUTH_TOKEN_URL`, `DOBBY_OAUTH_CLIENT_ID`, `DOBBY_OAUTH_CLIENT_SECRET`, `DOBBY_OAUTH_SCOPE`, `DOBBY_OAUTH_AUDIENCE` | none | Any other OAuth 2.0 server that gives tokens for client credentials. The last two only if it wants them. |
| `DOBBY_GATEWAY_SECRET_HEADERS` | none | More headers that the gateway wants and nobody gets to see, as a JSON object in single quotes. |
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
| `HTTPS_PROXY`, `HTTP_PROXY` | none | A company proxy for what Dobby reads outside. Your shell's value comes first. |
| `NO_PROXY` | none | More hosts to reach without the proxy, separated by commas. Dobby's own parts are always exempt. |
| `DOBBY_MAX_UPLOAD_MB` | `250` | The largest file that can be handed over, in megabytes. More than 250 is not possible. |
| `DOBBY_DB_PASSWORD` | `dobby` | Password of the database, which only Dobby's own services can reach. Set it before the first start; to change it later, see [OPERATIONS.md](docs/OPERATIONS.md#changing-the-database-password). Use letters, digits, `-` and `_` only: it becomes part of an address. |
| `DOBBY_SANDBOX_MEMORY` | `3g` | The most memory the sandbox may use. |
| `DOBBY_SANDBOX_CPUS` | `2` | The most processor cores the sandbox may use. |

Not in `.env.example`, but read when set: `DOBBY_LOG_LEVEL` (`DEBUG`, `INFO`, `WARNING` or
`ERROR`; default `INFO`), and for `compose.proxy.yaml` `DOBBY_EXTRA_CA` and `DOBBY_BUILD_NETWORK`
(see [Behind a company proxy](#behind-a-company-proxy)). Docker Compose itself reads
`COMPOSE_PROFILES` and `COMPOSE_FILE` there.

A gateway named in `.env` is set up once, on the first start that sees it. After that it follows
the address and key in `.env` until somebody changes or removes it in the app; from then on the
app decides. Budgets, permissions, people and models are set in the app, under Setup.

## Connecting a gateway

A gateway is anything that answers `POST /chat/completions` in the manner of the OpenAI API, or a
provider in the [table below](#using-a-providers-own-key).
Connect one in `.env`, or under Setup, Gateways, where each preset shows its note and warning.

Dobby runs in containers, so `localhost` in an address means the container itself. **A server on
the same computer is `http://host.docker.internal:PORT/v1`.** When you enter `localhost` anyway,
the error says which address to use. On Docker Desktop this is meant to reach servers that listen
only on `127.0.0.1` too, which has not been tried. With Docker Engine on Linux the server has to
listen on all addresses (`0.0.0.0`; for Ollama, `OLLAMA_HOST=0.0.0.0`), and there it was tried with
a stand-in server.

| Gateway | In `.env` | Traps |
|---|---|---|
| OpenRouter | `OPENROUTER_API_KEY=…` | Dobby asks with every request for providers that do not train on your data (`data_collection: deny`), so OpenRouter refuses a model that only other providers serve. See [Data and privacy](#data-and-privacy) before you change that. |
| AgentRouter | `DOBBY_GATEWAY_PRESET=agentrouter`<br>`DOBBY_GATEWAY_KEY=…` | See the warning [below](#agentrouter). It publishes no prices: enter them under Setup, Models, or a job with a firm budget will not start. |
| LiteLLM proxy | `DOBBY_GATEWAY_PRESET=litellm`<br>`DOBBY_GATEWAY_URL=http://host.docker.internal:4000/v1`<br>`DOBBY_GATEWAY_KEY=…` | Prices and abilities come from the model settings of your proxy. A model without a price there has none in Dobby. |
| Ollama | `DOBBY_GATEWAY_PRESET=ollama`<br>`DOBBY_GATEWAY_URL=http://host.docker.internal:11434/v1` | Ollama cuts long conversations without saying so. Start it with `OLLAMA_CONTEXT_LENGTH=32768` or more, and enter the same number for the model under Setup, Models. Models whose name ends in "cloud" run at Ollama and are not free. |
| LM Studio | `DOBBY_GATEWAY_PRESET=lmstudio`<br>`DOBBY_GATEWAY_URL=http://host.docker.internal:1234/v1` | Turn on the server in LM Studio, and let it serve on the network. |
| vLLM | `DOBBY_GATEWAY_PRESET=vllm`<br>`DOBBY_GATEWAY_URL=http://host.docker.internal:8000/v1` | For tools, start vLLM with `--enable-auto-tool-choice` and the tool parser of the model. |
| Groq, Together AI, Vercel AI Gateway | `DOBBY_GATEWAY_PRESET=groq` (or `together`, `vercel`)<br>`DOBBY_GATEWAY_KEY=…` | Groq and Together publish no prices through their API. Dobby reads them from LiteLLM's public price list on GitHub: compare them with your contract. |
| Anything else | `DOBBY_GATEWAY_URL=https://host/v1`<br>`DOBBY_GATEWAY_KEY=…` | Dobby assumes nothing. If the gateway lists no prices, enter them under Setup, Models. If it lists no models, add the model by name there. |

For the three local servers the address line can be left out when the port is the usual one. With
the presets `ollama`, `lmstudio` and `vllm`, models cost nothing.

What applies to all of them:

- **Prices.** A job has a firm budget unless you say otherwise, and Dobby will not start a model
  call whose price it does not know. Enter the price under Setup, Models, or allow unknown prices
  in the job's limits.
- **Dobby says who it is.** Every request carries `User-Agent: Dobby/<version>`, and this cannot
  be changed.
- **A key is sent only to the host it was stored for.** Change the address and you enter the key
  again. Dobby does not follow an address that sends it on elsewhere.

To try a gateway and its model before giving it work:

```sh
docker compose exec api python -m dobby.gateway.check
```

It uses the default model, or the one named with `--gateway` and `--model`, makes about six tiny
calls that the gateway charges for, and says in plain words what works. With a real key, this is
the first thing to run.

### Using a provider's own key

A key from the company that makes or hosts the models works without any gateway in between. Paste
it under Setup, Gateways, where Dobby says what the text seems to be, judging by its form alone: it
never tries a key anywhere to find out whose it is. Or put it in `.env`:

| Provider | What to paste | In `.env` | Traps |
|---|---|---|---|
| Anthropic | An API key (`sk-ant-api…`) | `DOBBY_GATEWAY_PRESET=anthropic`<br>`DOBBY_GATEWAY_KEY=…` | Admin keys and the sign-in of Claude Code do not work. |
| OpenAI | An API key (`sk-proj-…`) | `DOBBY_GATEWAY_PRESET=openai`<br>`DOBBY_GATEWAY_KEY=…` | Admin keys do not work. |
| Google Gemini | An API key from Google AI Studio | `DOBBY_GATEWAY_PRESET=gemini`<br>`DOBBY_GATEWAY_KEY=…` | Without billing, Google may use what you send. People report that some keys of the newer kind (`AQ.…`) are refused. |
| Azure OpenAI, Microsoft Foundry | The endpoint and a key. Or sign in with [Entra ID](#signing-in-with-microsoft-entra-id), with the scope `https://ai.azure.com/.default` | `DOBBY_GATEWAY_PRESET=azure`<br>`DOBBY_GATEWAY_URL=https://RESOURCE.openai.azure.com`<br>`DOBBY_GATEWAY_KEY=…` | Models go by the names of your deployments, which Azure does not list: add each under Setup, Models. An old address with `/deployments/NAME` in it is understood. Claude needs the address that ends in `services.ai.azure.com`, and a deployment whose name begins with "claude". |
| Amazon Bedrock | A Bedrock API key and the region | `DOBBY_GATEWAY_PRESET=bedrock`<br>`DOBBY_GATEWAY_REGION=us-east-1`<br>`DOBBY_GATEWAY_KEY=…` | Short-term keys end within 12 hours. Claude models that AWS serves only at its older endpoint, such as Claude Opus 5.6, do not work. |
| Amazon Bedrock with IAM | An access key id, its secret, the region, and the session token if the id begins with `ASIA` | `DOBBY_GATEWAY_PRESET=bedrock`<br>`DOBBY_GATEWAY_REGION=us-east-1`<br>`DOBBY_AWS_ACCESS_KEY_ID=…`<br>`DOBBY_AWS_SECRET_ACCESS_KEY=…` | Temporary keys end, and Dobby cannot renew them. For models that are only at the older endpoint in the OpenAI format, the preset is `bedrock-runtime`. |
| Google Cloud (Vertex AI) | The JSON file of a service account with the role Vertex AI User | `DOBBY_GATEWAY_PRESET=vertex`<br>`DOBBY_GOOGLE_SERVICE_ACCOUNT='{…}'` | An API key does not work here; use Google Gemini for that. It lists no models: add them by name, such as `google/gemini-3.8-flash`. No Claude models. |
| Mistral, DeepSeek, xAI, Cerebras, Fireworks AI | An API key | `DOBBY_GATEWAY_PRESET=mistral` (or `deepseek`, `xai`, `cerebras`, `fireworks`)<br>`DOBBY_GATEWAY_KEY=…` | Mistral says it may train on what you send unless you opt out. For DeepSeek no clear statement was found. |

- **None of these has been tried with a real key.** They were built from the providers'
  documentation of December 2026 and tested against imitations of it. The pages of Google and AWS
  could not be opened where Dobby was built, only searched. Run the check above first.
- **Prices** come from LiteLLM's public price list, because these providers publish none through
  their API. A model that is not in it needs its price under Setup, Models.
- **What each provider says about training and keeping your data** is shown beside its preset, with
  the date it was read. Naming a provider in `.env` states that it does not train on your data.
- You can connect several and use one for the work and another for the review.

### Signing in with Microsoft Entra ID

For Azure, and for a company's own gateway that takes no fixed key but a token. Dobby fetches the
token, renews it some minutes before it ends, and keeps it in memory only. When the sign-in
service is away, jobs go on with the token they have, then wait, and go on by themselves.

An example with Azure API Management in front of the models:

1. In Entra, register an application for Dobby. Note its application (client) id and the directory
   (tenant) id, and create a client secret. Its value is shown only once.
2. Find the application id URI of the gateway, such as `api://1111aaaa-…`. That is what its
   `validate-azure-ad-token` or `validate-jwt` policy expects as the audience. If the policy asks
   for a role, have an administrator give that app role to Dobby's application.
3. In `.env`:

   ```sh
   DOBBY_GATEWAY_URL=https://company.azure-api.net/llm/v1
   DOBBY_GATEWAY_AUTH=entra
   DOBBY_ENTRA_TENANT_ID=contoso.onmicrosoft.com
   DOBBY_ENTRA_CLIENT_ID=00001111-aaaa-2222-bbbb-3333cccc4444
   DOBBY_ENTRA_CLIENT_SECRET='…'
   DOBBY_ENTRA_SCOPE=api://1111aaaa-…/.default
   DOBBY_GATEWAY_SECRET_HEADERS='{"Ocp-Apim-Subscription-Key": "…"}'
   DOBBY_MODEL=model-name
   ```

   The line with the header is needed only if the gateway wants a subscription key besides.

Under Setup you can also use a certificate in place of the secret, and enter the day the secret
ends, so that Dobby warns you a month before. When something is wrong, the message says whether
Entra gave no token, and which field to look at, or whether the gateway refused a good one. Not
there yet: signing in as a person with a device code, and managed identities.

Any other OAuth 2.0 server works in the same way with `DOBBY_GATEWAY_AUTH=oauth`, if it gives
tokens for client credentials. Dobby sends the id and the secret in a header, as the standard
wants, and in the form if the server does not know the client that way.

### AgentRouter

AgentRouter is reported to admit only programs it has approved. People report that other programs
get `401 "unauthorized client detected"` even with a valid key. Dobby recognises this answer and
says that the gateway refused Dobby, not your key, and that you can ask AgentRouter to admit Dobby
or use another gateway. Dobby never pretends to be another program to get in. Whether AgentRouter
admits Dobby today is not known: no call to it has been made.

People also report that it answers "content blocked" to requests in languages other than Chinese,
English, French, German and Russian.

## Choosing models

Under Setup, Models you choose one, and a second if you like:

| | Does | When empty |
|---|---|---|
| Default | Everything: it reads the request, does the work and writes its own summaries | No job can start |
| Review | Judges whether the sources support each statement, and reviews the result with a clean view | The default model |

One model is enough, and no check is left out then. A second one is worth naming for work that
others rely on, because it does not share the first one's blind spots. It should be about as
strong: if it is the stronger of the two, let it do the work. Each job can also name its own, and
the models of a job can be changed at any time. Dobby never changes the model by itself.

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

**Pages and drawings.** In trials, people would have acted wrongly on every second result of a small
model, also where it looked right. So a model makes pages and drawings only if it is known to be
large: by its stated price, and because it reasons. Others make words, tables and files from data.
You can change this on the model's row. To find out first what your model can do, let it answer 80
invented requests, for about 1 to 10 dollars depending on its price:

```sh
docker compose run --rm evals pages --model "OpenRouter/vendor/model-name"
```

It says yes or no and why, and changes nothing. [What it asks and what it costs](backend/evals/README.md#may-this-model-make-pages).

A model for this kind of work should call tools reliably and have a context window of some tens
of thousands of tokens. No real model has been run through Dobby yet, so there is no list of
models that do well.

## When Dobby asks

Dobby asks before anything leaves your computer or cannot be undone. While it works, it asks only
for what a person has: a wish, a fact about your world, money or permission.

- Where no guess is sensible it always asks, and does everything else meanwhile.
- Where it has a guess it goes on with it. It also asks if a wrong guess would change who receives
  something, the cost or the result, with at most two such questions at the start and three open at
  once later. Every guess that is still open stands with the result.

There is no setting for more questions. If you want to see something first, write it into the
request: "Show me the outline before you write the report." Dobby then waits for your word.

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
| GitHub | A download of LiteLLM's public price list, whenever a gateway of a kind that publishes no prices is refreshed (the providers above, Groq and Together AI), which is once a day. Nothing of yours is in the request. |
| Mail servers, MCP servers, other websites | Only what you approved, or what your permissions allow without asking. As shipped, everything that changes, shares, publishes or spends asks first. |

Code that a job runs is in a sandbox with no internet and none of your keys.

**OpenRouter.** Dobby sends `provider: {"data_collection": "deny"}` with every request, so
OpenRouter uses only providers that do not train on what you send. Under Setup, Gateways you can add
"keep nothing after answering" (`zdr`). To lift the restriction you have to say so twice: in the
gateway's entry, and in the organisation's limits under Setup, Limits, which require it as shipped.
For other gateways Dobby cannot enforce this. It goes by what you state about them, and each
gateway's entry says in words what is really done.

**By naming another gateway in `.env` you state that it does not train on your data.** Dobby does
not ask you, as it does in the app, and starts working. If you do not know, or it does, untick this
in the gateway's entry under Setup, Gateways: Dobby then refuses to use it until you allow such
gateways under Setup, Limits.

**Keys.** Keys of gateways, tokens of MCP servers and webhook tokens are stored in the database
encrypted with AES-256-GCM. The master key is a file in the `keys` volume. The API never returns
a key, only its last four characters. Keys in `.env` are also there in plain text, and search and
mail keys are only there. Passcodes are stored as scrypt hashes.

**Deleting**

- One job, with its files, sources and record: on the job's page. The organisation's limits can
  also delete finished jobs after a number of days.
- A gateway and its key: Setup, Gateways.
- Everything: `docker compose --profile demo --profile evals down -v`. Without the profiles, the
  results of prompt measurements stay. Then delete `.env` if it holds keys.

## Backup, restore and upgrade

The database and two folders hold everything: the volumes `database`, `blobs` (files) and `keys`
(the master key). A database without its `keys` cannot open the stored credentials.

[docs/OPERATIONS.md](docs/OPERATIONS.md) has the few commands for a [backup](docs/OPERATIONS.md#backup)
and for a [restore](docs/OPERATIONS.md#restore), and says how to move to another machine and how to
change keys and passwords. All of it was run here, on Linux.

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
COMPOSE_FILE=compose.yaml:compose.proxy.yaml
```

On Windows, write a semicolon in the last line instead of the colon. It makes every
`docker compose` command use the second file as well. Then:

```sh
docker compose up -d --build
```

The certificate is used during the build and mounted while Dobby runs; it is not stored in an
image. `DOBBY_BUILD_NETWORK=host` is for a proxy that listens only on this computer's `127.0.0.1`,
which a build cannot reach otherwise.

Two more things:

- The bundled search does not read `HTTPS_PROXY`. Name the proxy in `searxng/settings.yml`, where
  a commented example shows how.
- `HTTPS_PROXY` in your shell is passed to the containers too, and comes before the line in `.env`.
  If it points to `127.0.0.1`, they cannot reach it. Unset it in the shell before you run
  `docker compose`, and put the `host.docker.internal` form in `.env`.

The images were built here in this way, behind such a proxy.

## When something is wrong

Look first at Setup, Health, and at:

```sh
docker compose ps
docker compose logs --tail 100 api worker
```

Logs are one JSON object for each line. `DOBBY_LOG_LEVEL=DEBUG` in `.env` says more.

**The port is taken.** "port is already allocated" or "ports are not available": set `DOBBY_PORT`
to another number and run `docker compose up -d` again. No other port is opened on your computer.

**`docker compose down` says "Resource is still in use".** You started Dobby with a profile and
stopped it without. Use the same one: `docker compose --profile demo down`.

**A change in `.env` does nothing.** A variable of the same name in your shell comes first; see
[Settings](#settings). For a gateway that somebody changed in the app, the app decides.

**The page does not open.** `docker compose ps` should show `api`, `db`, `sandbox`, `searxng` and
`web` as healthy within a minute or two. `web` starts only when `api` is healthy, and `api` only
when `db` is. `curl http://localhost:8080/api/health` answers `{"ok":true,…}` when the API works.

**"Dobby does not answer to …".** You opened it by a name it does not know. Add the name to
`DOBBY_ALLOWED_HOSTS`. A reverse proxy in front of Dobby has to pass the `Host` header on
unchanged.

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
  can be done in the app under Setup, Models, *What the models
  are told*.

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

Here, `list`, `run`, `rollback` and a very short `optimise` were run in the container against the
demonstration gateway, which only shows that they start and end properly. The search found nothing
better, so no wording has been put in use this way. `promote` was not run in the container.

## Working on Dobby

`./check.sh` runs the checks of every part and shows only what fails. `./check.sh quick` leaves out
the backend's tests and takes about a minute. By hand, in the folder of one part:

| Part | Folder | Check |
|---|---|---|
| API and worker (Python 3.14, uv) | `backend/` | `uv run pytest -n auto --dist loadfile` · `uv run ruff check . && uv run ruff format --check . && uv run ty check` |
| Web app (React, TypeScript) | `frontend/` | `npm run check && npm run check:api` · in a browser, not in `check.sh`: `npm run test:e2e` |
| Sandbox | `sandbox/` | `uv run pytest` · the same three as above · in the built image, not in `check.sh`: see its README |
| Shelf for pages (TypeScript) | `sandbox/shelf/` | `npm run check` · in a browser, not in `check.sh`: `npm run test:frame` |
| Demonstration gateway | `mock_gateway/` | `uv run pytest` · the same three |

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
- Backup, restore (into empty volumes and over newer content), changing the master key and changing
  the database password, as written in [docs/OPERATIONS.md](docs/OPERATIONS.md).

Not tested:

- **No call to a real gateway or provider has been made, and no real token was ever fetched.** No
  key was available where Dobby was built. OpenRouter, AgentRouter, LiteLLM, Ollama, LM Studio,
  vLLM, the providers in [the table](#using-a-providers-own-key) and Microsoft Entra ID are
  supported from their documentation and from scripted imitations, not from use.
- **Prompts have been measured only against stand-in models,** not against the model you will
  use. Expect to run the measurements above with your own model.
- **It has not run on Docker Desktop,** on macOS or on Windows.
- **The arm64 images have not been built.**
- A build without a proxy file has not been made: the machine it was built on has no other way
  out. Starting without the proxy file, from images built with it, works.
- Real web search, sending real email and real MCP servers.
- A first build from nothing: how long it takes, and how much it downloads.

There is no licence file yet. Until the owner adds one, the usual rules of copyright apply. What others
made, and under which licence, is in [docs/LICENCES.md](docs/LICENCES.md).
