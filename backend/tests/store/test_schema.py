import asyncio
from datetime import timedelta
from decimal import Decimal

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import func, inspect, select, text, update
from sqlalchemy.exc import IntegrityError

from dobby.contract import (
    CheckMethod,
    ClaimKind,
    ClauseOrigin,
    CommandKind,
    CommandTiming,
    DeliverableKind,
    JobStatus,
    KeptAbout,
    Located,
    Phase,
    Role,
    SourceKind,
    SpendPurpose,
    StrandRole,
    Verb,
)
from dobby.core.canonical import canonical_json
from dobby.core.errors import Unavailable
from dobby.store import tables as t
from dobby.store.migrate import upgrade, wait_for_schema
from dobby.store.session import Database
from tests.support.points import point
from tests.support.rows import MOMENT, job_file, job_row


async def test_migrations_produce_exactly_the_tables_in_the_code(database):
    async with database.engine.connect() as connection:
        differences = await connection.run_sync(
            lambda c: compare_metadata(MigrationContext.configure(c), t.Base.metadata)
        )
    assert differences == []


async def test_processes_that_start_together_migrate_an_empty_database_once(empty_database_url):
    databases = [Database(empty_database_url) for _ in range(3)]
    waiting = asyncio.create_task(wait_for_schema(databases[0], wait_seconds=30))
    await asyncio.gather(*(upgrade(database) for database in databases))
    await waiting
    async with databases[0].engine.connect() as connection:
        names = await connection.run_sync(lambda c: set(inspect(c).get_table_names()))
    assert names == {*t.Base.metadata.tables, "alembic_version"}
    for database in databases:
        await database.close()


async def test_waiting_for_a_schema_that_never_comes_says_what_to_check(empty_database_url):
    database = Database(empty_database_url)
    with pytest.raises(Unavailable, match="Check that the api service started"):
        await wait_for_schema(database, wait_seconds=0.2)
    await database.close()


async def test_a_database_from_a_newer_version_is_left_alone(database):
    async with database.session() as session:
        await session.execute(text("UPDATE alembic_version SET version_num = 'fromfuture'"))
    with pytest.raises(Unavailable, match="newer version"):
        await upgrade(database)


async def test_an_unreachable_database_is_named_in_the_error():
    database = Database("postgresql://nobody@127.0.0.1:1/none")
    with pytest.raises(Unavailable, match="DOBBY_DATABASE_URL"):
        await upgrade(database, wait_seconds=0.2)


async def test_deleting_a_job_removes_all_of_its_data(database):
    """Fills every table that belongs to a job, so a new one that is forgotten fails here."""
    async with database.session() as session:
        session.add_all(everything_a_job_can_have())
    owned = {
        table.name
        for table in t.Base.metadata.sorted_tables
        if any(
            key.column.table.name in {"jobs", "deliverables"} and key.ondelete == "CASCADE"
            for key in table.foreign_keys
        )
    }
    kept_when_empty = {"evidence"}  # belongs to a claim
    async with database.session() as session:
        for name in owned | kept_when_empty:
            assert await _count(session, name) > 0, f"add a row of {name} to this test"
        await session.delete(await session.get_one(t.JobRow, "job_x"))
    async with database.session() as session:
        for name in owned | kept_when_empty:
            assert await _count(session, name) == 0, name
        kept = (await session.scalars(select(t.KeptRow))).one()
        assert kept.job_id is None
        assert await _count(session, "day_budgets") == 1
        assert await _count(session, "files") == 1


async def test_values_come_back_as_they_were_stored(database):
    payload = {"payload": {"b": 1e16, "a": "é\u0000"}}
    async with database.session() as session:
        job = job_row(status=JobStatus.WAITING, phase=Phase.WORK)
        session.add(job)
        session.add(
            t.ActionRow(
                job_id=job.id, tool="send_email", verb=Verb.SHARE, title="Send",
                destination="ann@example.org", canonical=canonical_json(payload),
                fingerprint="f", proposed_at=MOMENT,
            )
        )  # fmt: skip
        strand = t.StrandRow(
            job_id=job.id, role=StrandRole.LEAD, title="Lead", model="m", created_at=MOMENT
        )
        session.add(strand)
        session.add(
            t.MessageRow(
                job_id=job.id, strand_id=strand.id, position=0, role="assistant",
                kind=t.MessageKind.SAID,
                raw={"z": 1, "a": {"y": 2, "b": "NUL \x00 and lone \ud800"}}, created_at=MOMENT,
            )
        )  # fmt: skip
        session.add(
            t.SpendEntryRow(
                job_id=job.id, day=MOMENT.date(), purpose=SpendPurpose.WORK, model="m",
                reserved_usd=Decimal("0.0000000123"), at=MOMENT,
            )
        )  # fmt: skip
    async with database.session() as session:
        stored = (await session.scalars(select(t.JobRow))).one()
        assert (stored.status, stored.phase) == (JobStatus.WAITING, Phase.WORK)
        assert stored.created_at == MOMENT
        assert stored.stall is None
        assert await session.scalar(select(func.count()).where(t.JobRow.stall.is_(None))) == 1
        action = (await session.scalars(select(t.ActionRow))).one()
        assert action.canonical == canonical_json(payload)
        assert action.payload == payload["payload"]
        message = (await session.scalars(select(t.MessageRow))).one()
        assert list(message.raw) == ["z", "a"]
        assert message.raw["a"]["b"] == "NUL \ufffd and lone ?"
        entry = (await session.scalars(select(t.SpendEntryRow))).one()
        assert entry.reserved_usd == Decimal("0.0000000123")


async def test_parallel_reservations_cannot_together_exceed_a_limit(database):
    async with database.session() as session:
        session.add(job_row(id="job_x"))
        session.add(t.JobBudgetRow(job_id="job_x"))

    async def reserve() -> bool:
        async with database.session() as session:
            budget = t.JobBudgetRow
            result = await session.execute(
                update(budget)
                .where(budget.job_id == "job_x", budget.spent_usd + budget.reserved_usd + 1 <= 5)
                .values(reserved_usd=budget.reserved_usd + 1)
                .returning(budget.job_id)
            )
            return result.first() is not None

    assert sum(await asyncio.gather(*(reserve() for _ in range(12)))) == 5


async def test_an_error_does_not_repeat_what_was_being_stored(database):
    async with database.session() as session:
        session.add(job_row(id="job_x"))
    with pytest.raises(IntegrityError) as caught:
        async with database.session() as session:
            session.add(job_row(id="job_x", request="private words"))
    assert "private words" not in str(caught.value)


async def test_a_forgotten_transaction_is_ended(database):
    """Everyone who follows the event log waits for a transaction that has added to it."""
    async with database.session() as session:
        limit = await session.scalar(text("SHOW idle_in_transaction_session_timeout"))
    assert limit == "1min"


async def _count(session, table: str) -> int:
    return await session.scalar(select(func.count()).select_from(t.Base.metadata.tables[table]))


def everything_a_job_can_have() -> list[t.Base]:
    job, at = "job_x", MOMENT
    return [
            t.PersonRow(id="per_x", name="Ann", role=Role.MEMBER, created_at=at),
            t.DayBudgetRow(day=at.date()),
            job_row(id=job),
            t.JobGrantRow(job_id=job, person_id="per_x"),
            t.BriefRow(job_id=job, version=1, author="agent", created_at=at),
            t.ClauseRow(id="cls_x", job_id=job, number=1, text="x", origin=ClauseOrigin.READ),
            point(job, at),
            t.CommandRow(
                job_id=job, number=1, kind=CommandKind.STEER, timing=CommandTiming.NOW, by="Ann",
                at=at,
            ),
            t.MilestoneRow(job_id=job, text="x", at=at),
            t.DecisionRow(job_id=job, text="x", rationale="x", by="agent", at=at),
            t.AskAnswerRow(job_id=job, round=1, ask_id="x", asked={}, by="Ann", at=at),
            t.ChoiceRow(job_id=job, number=1, matter={}, claim_number=1, changed_at=at),
            t.OutcomeRow(
                id="out_x", job_id=job, round=1, status=JobStatus.PARTIAL, headline="x",
                decided_at=at,
            ),
            t.DeliverableRow(
                id="dlv_x", job_id=job, kind=DeliverableKind.DOCUMENT, title="x", filename="x.md",
                media_type="text/markdown", created_at=at,
            ),
            t.FileRow(
                id="fil_x", name="x", media_type="x", size_bytes=1, sha256="x", uploaded_at=at
            ),
            t.StrandRow(
                id="str_x", job_id=job, role=StrandRole.LEAD, title="x", model="x", created_at=at
            ),
            t.ConflictRow(job_id=job, summary="x", created_at=at),
            t.JobBudgetRow(job_id=job),
            t.EventRow(job_id=job, type="x", actor="x", at=at, data={}),
            t.KeptRow(
                id="kpt_x", person_id=None, by="Ann", text="x", about=KeptAbout.METHOD,
                job_id=job, created_at=at, updated_at=at,
            ),
            t.VerdictRow(job_id=job, outcome_id="out_x", correct=True, by="Ann", at=at),
            t.DeliverableVersionRow(
                deliverable_id="dlv_x", number=1, author="agent", size_bytes=1, sha256="x",
                created_at=at,
            ),
            t.LockedPassageRow(deliverable_id="dlv_x", text="x", by="Ann", created_at=at),
            job_file(job, "fil_x"),
            t.MaterialPartRow(job_id=job, file_id="fil_x", start=0, end=1, how="shown", at=at),
            t.ReproductionRow(
                job_id=job, file_id="fil_x", command="x", failed=True, created_at=at
            ),
            t.SourceRow(
                id="src_x", job_id=job, number=1, kind=SourceKind.FILE, title="x", file_id="fil_x",
                retrieved_at=at, sha256="x", text_sha256="x",
            ),
            t.KnownAddressRow(job_id=job, digest="x"),
            t.ClaimRow(
                id="clm_x", job_id=job, number=1, text="x", kind=ClaimKind.FINDING,
                strand_id="str_x", created_at=at,
            ),
            t.CheckRow(
                job_id=job, runner="x", name="x", method=CheckMethod.CODE, clause_id="cls_x",
                deliverable_id="dlv_x", created_at=at,
            ),
            t.ActionRow(
                id="act_x", job_id=job, tool="x", verb=Verb.SHARE, title="x", destination="x",
                canonical=b"{}", fingerprint="x", strand_id="str_x",
                proposed_at=at + timedelta(minutes=1),
            ),
            t.MessageRow(
                id="msg_x", job_id=job, strand_id="str_x", position=0, role="user", raw={},
                kind=t.MessageKind.NEWS, created_at=at,
            ),
            t.NoteRow(
                job_id=job, strand_id="str_x", kind=t.NoteKind.RUNNING, text="x", created_at=at
            ),
            t.SpendEntryRow(
                job_id=job, strand_id="str_x", day=at.date(), purpose=SpendPurpose.WORK, model="x",
                reserved_usd=Decimal(1), at=at,
            ),
            t.KeptUseRow(kept_id="kpt_x", job_id=job, text="x", at=at),
            t.FactRow(job_id=job, key="x", value="x", claim_id="clm_x", changed_at=at),
            t.EvidenceRow(
                claim_id="clm_x", source_id="src_x", quote="x", located=Located.EXACT
            ),
            t.ToolCallRow(
                job_id=job, number=1, strand_id="str_x", message_id="msg_x", call_id="x", step=1,
                tool="x", arguments={}, effect=True, action_id="act_x",
            ),
            t.RoundRow(job_id=job, number=1, by="Ann", model="m", opened_at=at),
            t.CutRow(
                strand_id="str_x", number=1, job_id=job, at_step=1, reason="start", tail_from=0,
                opening_id="msg_x", result_limit=1, equipment="x", tokens_before=1,
                tokens_after=1, parts=[], created_at=at,
            ),
    ]  # fmt: skip
