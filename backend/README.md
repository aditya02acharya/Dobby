# Dobby backend

One Python package, two processes: the API (`python -m dobby.main`) and the worker
(`python -m dobby.worker`). The design is in [ARCHITECTURE.md](../docs/ARCHITECTURE.md).

## Working on it

```sh
uv sync                              # Python 3.14 and every dependency
uv run pytest -n auto --dist loadfile  # each worker starts and removes its own Postgres
uv run ruff check . && uv run ruff format --check . && uv run ty check
uv run python -m dobby.main openapi  # the schema that the web app's types come from
```

Set `DOBBY_TEST_DATABASE_URL` to use a Postgres 19 server that is already running. Its user must be
allowed to create databases. Every test gets a database of its own, so it may commit and listen.

Settings are environment variables. `dobby/core/config.py` documents all of them.

## Changing a prompt

Prompts are in `dobby/prompts/text`. Measure a new wording before it ships:
[evals/README.md](evals/README.md).

## Adding a router

Create `dobby/api/<name>.py` with a `router`, then in `dobby/api/__init__.py` import the module and
add it to `ROUTERS`. Ask for what a route needs by type (`dobby/api/dependencies.py`):

```python
@router.post("/{job_id}/commands", status_code=201)
async def send_command(
    job_id: str, command: CommandCreate, services: ServicesDep, person: Member
) -> Command: ...
```

`CurrentPerson` is anyone signed in. `Member` and `Owner` also check the role. What a
person may do with one job is decided by `organisation.access`: `require_job(session, person,
job_id, Authority.CHANGE)`, or `visible_to(person)` as a condition on `JobRow` in lists.

Raise a `DobbyError` from `dobby/core/errors.py`, or a subclass; it becomes the right response.

## Adding a service

In `dobby/services.py`, add a field to `Services` and construct it in `build_services` from the
services above it. Nothing is global, and time comes from `clock`.

## Changing the database

Rows are in `dobby/store/tables`, grouped by what is written together. After changing one:

```sh
DOBBY_DATABASE_URL=postgresql://… uv run alembic revision --autogenerate --rev-id 0003 -m "what changed"
```

This writes a new migration; give it the number after the last one. Never edit one that is there
already, `0001` and `0002` included: a database that has been through it does not go through it
again, and lacks what you added. Say in the new one what existing rows get, so that old jobs still
open.

Point it at a database that has the current migrations. The API applies new ones when it starts,
and the worker waits for them with `store.migrate.wait_for_schema`. A test compares the migrations
with the tables.

Write state and its event in the same transaction:

```python
async with database.session() as session:
    job = await require_job(session, person, job_id, Authority.CHANGE)
    job.title = title
    await events.append(session, job.id, "job.title", {"title": title}, actor=person.name)
```
