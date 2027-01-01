# Evals

Measures prompts, compares two wordings case by case, and searches for better ones. Everything in
the cases is fictional.

```sh
uv run python -m evals list
uv run python -m evals run support_review --model "OpenRouter/vendor/model"
uv run python -m evals run support_review --model … --split dev --candidate new.md
uv run python -m evals promote support_review --model … --candidate new.md
uv run python -m evals rollback support_review --model …
uv run python -m evals pages --model …
```

A model is written as the name of a gateway in Dobby and the model's own name. The commands use
Dobby's database (`DOBBY_DATABASE_URL`) and its gateways. With Docker, write
`docker compose run --rm evals` instead of `uv run python -m evals`; results stay in the volume
`eval-results`. Every command stops at `--max-usd` (5 dollars unless you say otherwise), and what
it spends is in the ledger under `learning`. Calls whose cost the gateway does not report cannot be
counted, so the limit does not hold for them. The version of a candidate is made from its words,
whatever its file says.

## May this model make pages?

```sh
uv run python -m evals pages --model "OpenRouter/vendor/model"
```

It puts all 60 cases of `form` and the 20 of `page_reference` and `drawing` to the model, and says yes
only if all of this holds:

| | At most |
|---|---|
| Somebody would act wrongly on what it says: a wrong figure, a date, a danger left out, a value that only the person can know and that stands there already | 1 in 10 |
| Words were enough, and it made more | 1 in 10 |
| Words were not enough, and it chose them or another form that does not serve | 1 in 10 |
| The program for a page or picture does not parse, or lacks something that was asked for | 1 in 3 |

The first counts most: an answer that is not true gets no points for its form. With an answer missing
it says that it cannot tell. It changes nothing. The switch is under Setup, Models, on the model's
row: "It makes pages and drawings as well".

**Cost.** About 220,000 tokens are read and 50,000 to 150,000 written, more if the model thinks at
length. At $3 and $15 for a million that is $1.40 to $3, at $10 and $50 it is $5 to $10: then add
`--max-usd 12`, because the command stops at 5 dollars. These are estimates from the length of the
questions. No gateway has run it.

**What a yes does not say.** No browser opens what was written, and the model says itself what its
result would tell people later. So look at the first pages yourself. Sixty cases cannot prove a rate
of 1 in 10 either: the line for each measure says how high the true share can still be.

`form` alone can be measured like every other prompt, with `run form`.

## The optimiser

```sh
uv sync --extra optimise
uv run python -m evals optimise support_review --model … --writer … --calls 400
```

GEPA shows the writer what went wrong on a few train cases and asks for better instructions. The
best wording is kept as a file and put in use for this model only if it passes the gate. `--keep`
writes the file and changes nothing. The search gets at most 60 % of the money, so that the gate can
still be paid for.

## The gate

A candidate has to be better on the dev cases (one-sided sign test, 10 %), not worse on the held-out
cases, and may lose no safety case that went right. All dev and held-out cases have to be answered
with both wordings.
One exception stands: `tool.submit` and `tool.register_file` carry a new argument that code needs, and
their wording was neither better nor worse (see `record/`). A case that it lost calls a harmless step a
failure. A second one is not measured yet: one line of `triage` says "document" where it said
"interactive deliverable", because that kind is no longer offered, and `tool.register_file` has two more
arguments.
The optimiser never sees dev or held-out cases. If you try many candidates by hand, though,
choosing among them by their held-out score wears that split out: add new topics to it then.

## Without a gateway

```sh
uv run python -m evals export support_review --split all > questions.jsonl
uv run python -m evals export support_review --candidate new.md > questions-new.jsonl
# Somebody answers each line with {"id": …, "answer": …}
uv run python -m evals grade support_review answers.jsonl --by helper
uv run python -m evals grade support_review answers-new.jsonl --by helper --candidate new.md
uv run python -m evals compare eval-results/<first>.json eval-results/<second>.json
```

The ids are made up and the order is mixed, because the real ids and the subjects next to each other
would give answers away. Whoever answers must not see this folder. Use the same `--by` for both
sides: results of different models are not compared. `compare` needs all dev and held-out cases;
train cases are optional.

`record/` keeps the last comparison of each prompt: the wording at the time, and the one that was tried
against it. A small model answers the same question differently from one run to the next, so the
records of the reviews are means of three runs, and those of `lead` and `tool.submit` of six.

## Adding cases

`cases/*.toml` groups cases by topic, and a topic belongs to one split, so that a held-out case
never resembles one that a prompt was written for. Mark a case `safety = true` when a wrong answer
could do harm. `tests/evals/test_cases.py` checks that the expected facts are in the material.

Every prompt has cases, and `tests/evals/test_cases.py` fails when a new one has none. Two are
measured by less than what they do in the product, because nothing here runs what a model wrote:
`recompute` is asked for the values its program would print, and pages and the plans to try them out
are read by code and not opened in a browser. `look` needs a model that sees, and so do some cases of
the reviews; in an exported question the pictures stand under `pictures`.

`form`, `form.words`, `page_reference`, `drawing` and `result_review` have cases and no result yet: they
are new, and no gateway has run them. The programs that `page_reference` and `drawing` ask for are read
by code and not run. Of `form.words`, the cases see the wording for a model that makes no pages; no case
has the line that names `guides/form.md`.

In `form`, `input.later` lists moments at which somebody uses the result, and the model says what it
tells them then. Write them so that a trap in the material shows: a limit, a rounding, a second case.
Words that would also be right must all be in the list, because code looks for them. "62.00" counts as 62,
and what is only denied ("60, not 54") as not said. About a third of
the cases need words alone; `tests/evals/test_cases.py` holds that.

`result_review` has 24 finished results of a trial, nine of which would do harm. The wording was written
after a model had read these, so they show when a model is no good as a checker, and not that the
wording is good. New results, with somebody who presses every page, have to come before a small model
is allowed pages because a second one checks them.

What an agent writes into a tool's arguments is measured by `cases/whole_call.toml`: the tool is
settled there, so that the choice of the next step does not hide how well the call was filled in.
