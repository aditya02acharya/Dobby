# Evals

Measures prompts, compares two wordings case by case, and searches for better ones. Everything in
the cases is fictional.

```sh
uv run python -m evals list
uv run python -m evals run support_review --model "OpenRouter/vendor/model"
uv run python -m evals run support_review --model … --split dev --candidate new.md
uv run python -m evals promote support_review --model … --candidate new.md
uv run python -m evals rollback support_review --model …
```

A model is written as the name of a gateway in Dobby and the model's own name. The commands use
Dobby's database (`DOBBY_DATABASE_URL`) and its gateways. With Docker, write
`docker compose run --rm evals` instead of `uv run python -m evals`; results stay in the volume
`eval-results`. Every command stops at `--max-usd` (5 dollars unless you say otherwise), and what
it spends is in the ledger under `learning`. Calls whose cost the gateway does not report cannot be
counted, so the limit does not hold for them. The version of a candidate is made from its words,
whatever its file says.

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
failure.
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

What an agent writes into a tool's arguments is measured by `cases/whole_call.toml`: the tool is
settled there, so that the choice of the next step does not hide how well the call was filled in.
