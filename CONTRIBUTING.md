# Contributing

Dobby is four parts in one repository. Each has a README that says how to run and test it:
[backend](backend/README.md), [frontend](frontend/README.md), [sandbox](sandbox/README.md) and
[mock_gateway](mock_gateway/README.md). How they fit together is in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), and what Dobby has to do is in
[docs/SPEC.md](docs/SPEC.md).

## Before you send a change

- Somebody other than its author reviews every change. With coding agents, that is the `reviewer` in
  `.claude/agents/`.
- Run the tests of the part you touched and `./check.sh quick`; before a larger change goes in,
  `./check.sh`. [README.md](README.md#working-on-dobby) has the single commands.
- A fix comes with a test that fails without it.
- If you changed `backend/dobby/contract/` or the gateway presets, run `npm run codegen` in
  `frontend/`.
- If you changed a table, add a new migration as described in the backend's README. A migration that
  is in the repository is never edited: somebody's database has already been through it.
- If you changed what a person has to set or do, change `README.md`, `.env.example` and the pages
  in `docs/` with it. `backend/tests/docs/` compares them with the compose files and fails when
  they drift apart.

## How the code is written

- Python 3.14, typed throughout, `ruff` (line length 100) and `ty` clean. TypeScript in the web app.
- Small modules with one responsibility and plain names. No `utils.py`, no dead code, no
  placeholder implementations, no invented data in product code.
- Comments say why, not what.
- Nothing is global. Services are built once in `backend/dobby/services.py`; time comes from the
  clock.
- Tests run against a real Postgres and the mock gateway, not against mocks of Dobby's own code.

## How the words are written

Everything a person reads, in the app, in errors and in these pages, is in plain English with
British spelling. A message says what happened and what to do next, and names the place in the app
as the app names it: "under Setup, Models".

## Prompts

A prompt in `backend/dobby/prompts/text/` is changed only with a measurement that shows the new
wording to be better: see [backend/evals/README.md](backend/evals/README.md).

## Security

Do not open a public issue for a security problem. See [docs/SECURITY.md](docs/SECURITY.md).

## Licence

The repository has no licence file yet. Until the owner chooses one, contributions cannot be
accepted under stated terms; ask the owner first.
