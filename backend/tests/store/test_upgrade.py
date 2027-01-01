"""A database made by any earlier version becomes one of this version, with everything in it."""

import json
from collections.abc import AsyncGenerator
from datetime import timedelta
from typing import Any

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import delete, event, text
from sqlalchemy.ext.asyncio import AsyncConnection

from dobby.contract import DeliverableKind, Digest, JobStatus, RoundStatus, Used
from dobby.services import Services
from dobby.store import tables as t
from dobby.store.migrate import upgrade
from dobby.store.session import Database
from tests.store.test_schema import everything_a_job_can_have
from tests.support.earlier_shapes import COMMITS, go_back
from tests.support.rows import MOMENT

_SHAPE = (
    """SELECT table_name || '.' || column_name, concat_ws(' ', udt_name, character_maximum_length,
        numeric_precision, numeric_scale, is_nullable, column_default, is_identity)
    FROM information_schema.columns WHERE table_schema = 'public'""",
    """SELECT conrelid::regclass || '.' || conname, pg_get_constraintdef(oid) FROM pg_constraint
    WHERE connamespace = 'public'::regnamespace""",
    "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public'",
)
_REQUIRED = text(
    """SELECT column_name, udt_name FROM information_schema.columns
    WHERE table_name = :table AND is_nullable = 'NO' AND is_identity = 'NO'"""
)
_EMPTY = {
    "timestamptz": MOMENT,
    "bool": False,
    "jsonb": "[]",
    "json": "{}",
    "_text": [],
    "_int4": [],
    "bytea": b"",
}
_NUMBERS = {"int4", "int8", "float8", "numeric"}


async def _shape(database: Database) -> list[dict[str, str]]:
    async with database.engine.connect() as connection:
        found = [(await connection.execute(text(query))).all() for query in _SHAPE]
    return [{row[0]: row[1] for row in rows} for rows in found]


async def _put(connection: AsyncConnection, table: str, **values: Any) -> None:
    """A row in whatever shape the table has now. Values that are not given are empty."""
    required = await connection.execute(_REQUIRED, {"table": table})
    row = {name: 0 if kind in _NUMBERS else _EMPTY.get(kind, "") for name, kind in required}
    row |= {
        name: json.dumps(value) if isinstance(value, dict | list) and name in _JSON else value
        for name, value in values.items()
    }
    names = ", ".join(f'"{name}"' for name in row)
    places = ", ".join(f":{name}" for name in row)
    await connection.execute(text(f"INSERT INTO {table} ({names}) VALUES ({places})"), row)


_JSON = {"limits", "brief_limits", "prompt_versions", "clauses", "gaps", "raw", "data", "arguments"}


@pytest.fixture
async def earlier(empty_database_url: str) -> AsyncGenerator[Database]:
    """All tables, and no row in them."""
    database = Database(empty_database_url)
    await upgrade(database)
    yield database
    await database.close()


@pytest.mark.parametrize("commit", COMMITS)
async def test_the_tables_of_every_earlier_version_become_the_present_ones(earlier, commit):
    wanted = await _shape(earlier)
    async with earlier.engine.begin() as connection:
        await go_back(connection, commit)
    assert await _shape(earlier) != wanted
    await upgrade(earlier)
    assert await _shape(earlier) == wanted
    async with earlier.engine.connect() as connection:
        differences = await connection.run_sync(
            lambda c: compare_metadata(MigrationContext.configure(c), t.Base.metadata)
        )
    assert differences == []


async def test_an_upgrade_that_breaks_off_changes_nothing_and_can_be_repeated(earlier):
    wanted = await _shape(earlier)
    async with earlier.engine.begin() as connection:
        await go_back(connection, "f5226ea")
        await _put(connection, "jobs", id="job_1", limits={}, status="complete", round=1)
    before = await _shape(earlier)

    @event.listens_for(earlier.engine.sync_engine, "before_cursor_execute")
    def break_off(_connection: Any, _cursor: Any, statement: str, *_: Any) -> None:
        if "DROP TABLE notices" in statement:
            raise RuntimeError("the power went out")

    with pytest.raises(RuntimeError, match="power"):
        await upgrade(earlier)
    assert await _shape(earlier) == before
    event.remove(earlier.engine.sync_engine, "before_cursor_execute", break_off)
    await upgrade(earlier)
    assert await _shape(earlier) == wanted


async def _an_old_job(connection: AsyncConnection) -> None:
    """Of two rounds, partial, as the version of f5226ea wrote it."""
    line = {"id": "cls_1", "number": 1, "text": "Name the price.", "origin": "stated"}
    later = MOMENT + timedelta(hours=1)
    await _put(connection, "people", id="per_1", name="Ada", role="owner")
    await _put(connection, "jobs", id="job_1", limits={"model_locked": True, "budget_usd": "5"},
        brief_limits=[{"field": "model_locked", "value": "true"}], prompt_versions={}, round=2,
        status="partial", step=9, requested_by="Ada", requested_by_id="per_1", mode="substantial",
        model="g/m", phase="done")  # fmt: skip
    for number, name in enumerate(("offer.txt", "Offer.txt")):
        await _put(connection, "files", id=f"fil_{number}", name=name)
        await _put(connection, "job_files", job_id="job_1", file_id=f"fil_{number}")
    await _put(connection, "clauses", **line, job_id="job_1", active=True, required=True)
    await _put(connection, "briefs", job_id="job_1", version=1, clauses=[line])
    await _put(connection, "commands", id="cmd_1", job_id="job_1", kind="revise", text="Shorter.",
        by="Ada", status="applied", at=later, applied_at=later, applied_at_step=5)  # fmt: skip
    for key, blocking, guess in (("a", True, "Euros"), ("b", False, ""), ("c", False, "2026")):
        await _put(connection, "questions", id=f"qst_{key}", job_id="job_1", text="Which?",
            blocking=blocking, assumption=guess)  # fmt: skip
    await _put(connection, "deliverables", id="dlv_1", job_id="job_1", kind="document",
        title="Offer", filename="offer.docx", current_version=2)  # fmt: skip
    for number, at in ((1, MOMENT), (2, later)):
        await _put(connection, "deliverable_versions", deliverable_id="dlv_1", number=number,
            created_at=at)  # fmt: skip
        await _put(connection, "spend_entries", id=f"spd_{number}", job_id="job_1", day=MOMENT,
            purpose="work", basis="reported", actual_usd=number, at=at)  # fmt: skip
    for key, runner in (("line", "requirement_met"), ("cited", "citations_located"),
                        ("opens", "file_opens"), ("old", "reader_review")):  # fmt: skip
        await _put(connection, "checks", id=f"chk_{key}", job_id="job_1", runner=runner,
            name=runner, method="program", status="failed")  # fmt: skip
    for number in (1, 2):
        await _put(connection, "outcomes", id=f"out_{number}", job_id="job_1", round=number,
            status="partial", decided_at=MOMENT + timedelta(minutes=70 * number - 40),
            gaps=_OLD_GAPS, disclosures=_OLD_DISCLOSURES)  # fmt: skip
    for key, kind, status, origin, of_job in (
        ("own", "preference", "active", "person", None),
        ("all", "method", "active", "person", None),
        ("new", "method", "candidate", "job", "job_1"),
        ("no", "preference", "retired", "person", None),
    ):
        owner = "per_1" if kind == "preference" else None
        same = {"status": status, "text": f"Rule {key}.", "applies_to": "letters", "version": 1}
        await _put(connection, "memories", id=f"mem_{key}", kind=kind, origin=origin,
            person_id=owner, job_id=of_job, evidence="It helped.", **same)  # fmt: skip
        await _put(connection, "memory_versions", memory_id=f"mem_{key}", author="Ada", **same)
    await _put(connection, "memory_uses", memory_id="mem_own", job_id="job_1", version=1)


_OLD_GAPS = [
    {"text": "This question is still open: “Which?”", "resolution": "it is answered"},
    {"text": "Requirement 1, “Name the price.” in Offer: No price is given anywhere. Yes.",
     "clause_id": "cls_1", "check_id": "chk_line"},
    {"text": "“Every citation can be found” in Offer did not pass. c12: 0.71 < 0.9",
     "clause_id": None, "check_id": "chk_cited"},
    {"text": "“The file opens” in Offer could not be checked, so it may not hold. No sandbox.",
     "clause_id": None, "check_id": "chk_opens"},
    {"text": "“A reader” in Offer was checked before the file changed, so that no longer counts.",
     "clause_id": None, "check_id": "chk_old"},
]  # fmt: skip
_OLD_DISCLOSURES = [
    "The reviews were made by the same model that did the work, so it may share its own mistakes.",
    "The agent said when it handed the work in: “The price is missing.”",
    "2 search results were left out.",
]


@pytest.fixture
async def upgraded(earlier: Database) -> Database:
    async with earlier.engine.begin() as connection:
        await go_back(connection, "f5226ea")
        await _an_old_job(connection)
    await upgrade(earlier)
    return earlier


async def _read(database: Database, query: str) -> list[tuple[Any, ...]]:
    async with database.engine.connect() as connection:
        return [tuple(row) for row in await connection.execute(text(query))]


async def test_an_old_question_waits_only_where_the_work_waited(upgraded):
    assert await _read(
        upgraded, "SELECT number, asked, assumption, why, changes FROM questions ORDER BY id"
    ) == [
        (1, True, "", "Likely: Euros", "result"),
        (2, True, "Nothing. The work went on without an answer.", "", "result"),
        (3, True, "2026", "", "result"),
    ]


async def test_an_old_gap_says_first_what_is_wrong_and_what_to_do(upgraded):
    [(gaps, said, usual, others)] = await _read(
        upgraded, "SELECT gaps, said, usual, disclosures FROM outcomes WHERE round = 2"
    )
    assert [gap["text"] for gap in gaps] == [
        "This question is still open: “Which?”",
        "“Name the price.” is not met: No price is given anywhere.",
        "Something in it rests on words that are not in its source.",
        "Nobody could check this: “The file opens” in Offer.",
        "“A reader” in Offer was checked before the file changed, so that no longer counts.",
    ]
    assert [gap["finding"] for gap in gaps] == [gap["text"] for gap in _OLD_GAPS]
    assert [gap.get("to_do", "") for gap in gaps] == [
        "",
        "Tell Dobby to correct it, or accept it as it is.",
        "Tell Dobby to correct it, or accept it as it is.",
        "Look at it yourself, and accept it if it is right.",
        "Check it again.",
    ]
    assert (said, usual, others) == (
        "The price is missing.", _OLD_DISCLOSURES[:1], _OLD_DISCLOSURES[2:],
    )  # fmt: skip


@pytest.mark.parametrize(
    ("check", "old", "said"),
    [
        # What was found has words in it that also say how a check stands.
        ("chk_now", "Requirement 1, “Name the price.” in Offer, is not met. The total could not be"
         " checked. It is: 7.", "“Name the price.” is not met: The total could not be checked."),
        ("chk_line", "Requirement 1, “Name the price.” in Offer: 2026, is not met. No price is"
         " there.", "“Name the price.” is not met: No price is there."),
        ("chk_line", "Requirement 1, “Name the price.” in Offer: this was accepted in round 1. It"
         " said then: No price. It now says: No price and no date.",
         "“Name the price.” is not met: No price and no date."),
        ("chk_line", "Requirement 1, “Name the price.” in Offer: 2026 could not be checked, so it"
         " may not hold. No model.", "Nobody could check whether “Name the price.” is met."),
        ("chk_line", "Requirement 1, “Name every price.” in Offer, is not met. No price is there.",
         "No price is there."),
    ],
)  # fmt: skip
async def test_an_old_gap_is_not_taken_for_another_one(earlier, check, old, said):
    async with earlier.engine.begin() as connection:
        await go_back(connection, "923f876")
        await _put(connection, "jobs", id="job_1", limits={}, status="partial", round=1)
        await _put(connection, "clauses", id="cls_1", job_id="job_1", number=1,
            text="Name the price.")  # fmt: skip
        await _put(connection, "checks", id="chk_now", job_id="job_1",
            summary="The total could not be checked. It is: 7.")  # fmt: skip
        gap = {"text": old, "clause_id": "cls_1", "check_id": check}
        await _put(connection, "outcomes", id="out_1", job_id="job_1", round=1, gaps=[gap])
    await upgrade(earlier)
    [(gaps,)] = await _read(earlier, "SELECT gaps FROM outcomes")
    assert (gaps[0]["text"], gaps[0]["finding"]) == (said, old)


async def test_old_rounds_can_be_opened_with_what_they_ended_with(upgraded):
    rounds = await _read(
        upgraded,
        "SELECT number, status, command_id, versions_before, versions_after, materials, clauses,"
        " spent_usd, limits FROM rounds ORDER BY number",
    )
    first, second = rounds
    assert first[:5] == (1, "done", None, {}, {"dlv_1": 1})
    assert second[:5] == (2, "done", "cmd_1", {"dlv_1": 1}, {"dlv_1": 2})
    assert first[5].keys() == second[5].keys() == {"A", "B"}
    assert [line["origin"] for line in (*first[6], *second[6])] == ["read", "read"]
    assert (first[7], second[7]) == (1, 2)
    assert first[8] == second[8] == {"budget_usd": "5"}
    [(limits, in_brief, rules)] = await _read(
        upgraded, "SELECT limits, brief_limits, rules_version FROM jobs"
    )
    assert (limits, in_brief, rules) == ({"budget_usd": "5"}, [], 1)


async def test_rounds_of_the_version_that_had_the_table_and_did_not_fill_it(earlier):
    later = MOMENT + timedelta(hours=1)
    async with earlier.engine.begin() as connection:
        await go_back(connection, "2bfd14f")
        await _put(connection, "jobs", id="job_1", limits={}, status="complete", round=2, step=9)
        await _put(connection, "rounds", job_id="job_1", number=1, status="open")
        await _put(connection, "strands", id="str_1", job_id="job_1", role="lead", told_seq=7)
        await _put(connection, "commands", id="cmd_1", job_id="job_1", kind="revise", number=1,
            round=2, status="applied", at=later, applied_at=later, applied_at_step=5)  # fmt: skip
        for number, at in ((1, MOMENT), (2, later)):
            await _put(connection, "outcomes", id=f"out_{number}", job_id="job_1", round=number,
                status="complete", decided_at=at)  # fmt: skip
    await upgrade(earlier)
    assert await _read(
        earlier, "SELECT number, status, command_id FROM rounds ORDER BY number"
    ) == [
        (1, "done", None),
        (2, "done", "cmd_1"),
    ]
    assert await _read(
        earlier, "SELECT seen_at_step, routed_seq FROM commands c JOIN jobs j ON j.id = c.job_id"
    ) == [(5, 7)]


async def test_files_of_an_old_job_get_letters_and_names_of_their_own(upgraded):
    assert await _read(upgraded, "SELECT letter, path FROM job_files ORDER BY letter") == [
        ("A", "offer.txt"),
        ("B", "Offer (2).txt"),
    ]


async def test_memories_in_use_are_kept_and_proposals_wait_for_a_yes(upgraded):
    kept = await _read(upgraded, "SELECT id, person_id, text, about FROM kept ORDER BY id")
    assert kept == [
        ("mem_all", None, "Rule all. (for: letters)", "method"),
        ("mem_own", "per_1", "Rule own. (for: letters)", "result"),
    ]
    assert await _read(upgraded, "SELECT kept_id, job_id, by FROM kept_uses") == [
        ("mem_own", "job_1", "Ada")
    ]
    assert await _read(upgraded, "SELECT person_id, job_id, text, refused FROM suggestions") == [
        ("per_1", "job_1", "Rule new. (for: letters)", False)
    ]


async def test_files_of_0003_are_used_in_the_app_and_have_nothing_beside_them(services: Services):
    database = services.database
    async with database.session() as session:
        session.add_all(row for row in everything_a_job_can_have())
    files = "SELECT id, kind, title, filename, current_version FROM deliverables"
    before = await _read(database, files)
    async with database.engine.begin() as connection:
        await connection.execute(text("UPDATE deliverables SET kind = 'interactive'"))
        await connection.execute(text("ALTER TABLE deliverables DROP used, DROP beside"))
        await connection.execute(text("UPDATE alembic_version SET version_num = '0003'"))
    await upgrade(database)
    assert [row[2:] for row in await _read(database, files)] == [row[2:] for row in before]
    page, *_ = await services.deliverables.of_job("job_x")
    assert (page.kind, page.used, page.beside) == (DeliverableKind.INTERACTIVE, Used.HERE, "")


async def test_what_0002_left_is_kept_and_says_that_nothing_more_was_recorded(services: Services):
    database = services.database
    async with database.session() as session:
        rows = everything_a_job_can_have()
        session.add_all(row for row in rows if not isinstance(row, t.AskAnswerRow))
        session.add(t.StandingWorkRow(id="stw_x", title="x", request="x", trigger={}, limits={},
            created_at=MOMENT))  # fmt: skip
        session.add(t.TriggerDeliveryRow(standing_id="stw_x", delivery_key="x", job_id="job_x",
            at=MOMENT))  # fmt: skip
    counted = " UNION ALL ".join(
        f"SELECT '{name}', count(*) FROM {name}"
        for name in t.Base.metadata.tables
        if name != "ask_answers"
    )
    before = await _read(database, counted)
    async with database.engine.begin() as connection:
        await go_back(connection, "a0d373d")
        await connection.execute(text("UPDATE alembic_version SET version_num = '0002'"))
    await upgrade(database)
    assert await _read(database, counted) == before
    assert await _read(
        database,
        "SELECT digest, digest_basis, spots, about, other_reading, own_fault, same_as, news"
        " FROM outcomes, checks, deliverables, trigger_deliveries",
    ) == [({}, "", [], [], "", False, None, None)]
    async with database.session() as session:
        await session.execute(delete(t.ChoiceRow))  # the one above has nothing to choose from
    detail = await services.jobs.detail("job_x")
    assert detail.if_stopped_now is not None
    assert detail.if_stopped_now.digest == Digest()
    async with database.session() as session:
        (await session.get_one(t.JobRow, "job_x")).status = JobStatus.PARTIAL
        (await session.get_one(t.RoundRow, ("job_x", 1))).status = RoundStatus.DONE
    detail = await services.jobs.detail("job_x")
    [round_one] = detail.rounds
    assert detail.outcome is not None
    assert detail.outcome.digest != Digest(), "read from its record"
    assert await _read(database, "SELECT digest, digest_basis FROM outcomes") == [({}, "")]
    assert round_one.outcome == detail.outcome.model_copy(update={"digest": Digest()})
