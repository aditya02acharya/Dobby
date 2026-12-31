"""Telling an agent what people did, however much else has happened."""

from datetime import timedelta

from dobby.contract import (
    CommandKind,
    CommandStatus,
    CommandTiming,
    DeliverableKind,
    Effect,
    KeptAbout,
    Limits,
    StrandRole,
)
from dobby.engine import news
from dobby.engine.agents import lead_strand
from dobby.engine.assembly import build_kit
from dobby.engine.kit import Hold
from dobby.engine.records import load_agreed
from dobby.engine.routing import route
from dobby.engine.words import read_words
from dobby.store.tables import (
    CommandRow,
    KeptRow,
    KeptUseRow,
    MessageRow,
    QuestionRow,
    StrandRow,
    StrandStatus,
)

from .harness import Engine

_MORE_THAN_A_PAGE = 620


async def held(engine: Engine) -> Hold:
    """A new job in the hands of this test."""
    kit = build_kit(engine.services)
    await engine.add_job()
    lease = await kit.leases.claim(1)
    assert lease is not None
    return Hold(kit, lease)


async def last_told(engine: Engine, job_id: str) -> str:
    return str((await engine.rows(MessageRow, job_id))[-1].raw["content"])


async def test_what_a_person_did_is_not_lost_behind_a_long_step(engine: Engine) -> None:
    """Three assistants bring hundreds of events in one step. The agent handed in its work without
    having heard what the person changed after them."""
    hold = await held(engine)
    kit, job_id, strand = hold.kit, hold.job_id, await lead_strand(hold)
    async with hold.write() as (session, _):
        for _ in range(_MORE_THAN_A_PAGE):
            await kit.events.append(session, job_id, "tool.started", {})
        await kit.events.append(session, job_id, "limits.changed", {}, engine.owner.name)
    await news.pass_on(hold, strand.id)
    async with hold.write() as (session, job):
        messages = await engine.rows(MessageRow, job.id)
    assert any("changed the limits" in str(each.raw) for each in messages)


async def test_going_back_is_told_with_what_to_read_again(engine: Engine) -> None:
    hold = await held(engine)
    strand = await lead_strand(hold)
    async with hold.write() as (session, job):
        data = {"number": 1}
        await hold.kit.events.append(session, job.id, "round.restored", data, engine.owner.name)
    await news.pass_on(hold, strand.id)
    told = await last_told(engine, hold.job_id)
    assert "Read a deliverable again before you change it." in told


async def test_wording_that_a_person_fixes_is_told_word_for_word(engine: Engine) -> None:
    """The next opening has it too, but that may be a hundred steps away."""
    hold = await held(engine)
    job_id, strand = hold.job_id, await lead_strand(hold)
    files, words = engine.services.deliverables, "There are 104 buses."

    async def told() -> tuple[bool, str]:
        is_work = await news.pass_on(hold, strand.id)
        return is_work, await last_told(engine, job_id)

    file = await files.create(job_id, DeliverableKind.DOCUMENT, "Report", "report.md")
    await files.write(job_id, file.id, f"{words} More follow.".encode())
    settled = await files.settle(job_id, file.id, words, engine.owner)
    now = f"{engine.owner.name} changed what stays as it is in report.md. Now:"
    assert await told() == (False, f"{now}\nKeep word for word: “{words}”")
    await files.unlock(job_id, file.id, settled.locked[0].id, engine.owner)
    assert await told() == (False, f"{now}\nNothing in it is fixed any more.")


async def test_a_yes_to_what_was_assumed_is_told_and_asks_for_nothing(engine: Engine) -> None:
    """The lead goes on calling it a guess in the work if it only hears of it at the next cut."""
    hold = await held(engine)
    strand, now = await lead_strand(hold), engine.clock.now()
    async with hold.write() as (session, job):
        point = QuestionRow(
            job_id=job.id, number=1, text="Leased buses, too?", why="", changes=Effect.RESULT,
            asked=True, assumption="With leased buses.", asked_at=now,
        )  # fmt: skip
        session.add(point)
    await engine.services.briefs.answer(hold.job_id, point.id, "With leased buses.", engine.owner)
    assert await news.pass_on(hold, strand.id) is False
    told = await last_told(engine, hold.job_id)
    assert told == (
        f"{engine.owner.name} confirmed what you assumed about “Leased buses, too?”: With leased "
        "buses. It is no assumption any more."
    )


async def test_a_kept_sentence_that_a_person_leaves_out_does_not_count_any_more(
    engine: Engine,
) -> None:
    hold = await held(engine)
    strand, now = await lead_strand(hold), engine.clock.now()
    async with hold.write() as (session, job):
        for number, text in enumerate(("Name the depot first.", "Prices without VAT."), start=1):
            kept_id = f"kpt_{number}"
            session.add(
                KeptRow(
                    id=kept_id, person_id=None, by="Ann", text=text, about=KeptAbout.METHOD,
                    created_at=now, updated_at=now,
                )
            )  # fmt: skip
            await session.flush()
            session.add(KeptUseRow(kept_id=kept_id, job_id=job.id, text=text, at=now))
    using = hold.kit.kept
    await using.drop(hold.job_id, "kpt_1", engine.owner)
    assert await news.pass_on(hold, strand.id) is False
    told = await last_told(engine, hold.job_id)
    assert "Name the depot first" not in told
    assert told.endswith("Only this still counts of it:\n- Prices without VAT.")
    await using.drop(hold.job_id, "kpt_2", engine.owner)
    await news.pass_on(hold, strand.id)
    assert (await last_told(engine, hold.job_id)).endswith("Nothing of it counts now.")


async def test_an_assistant_is_told_what_the_limits_are_now(engine: Engine) -> None:
    """What it started from has those from before, and nothing shows it the others."""
    hold = await held(engine)
    now = engine.clock.now()
    async with hold.write() as (session, job):
        assistant = StrandRow(
            job_id=job.id, role=StrandRole.ASSISTANT, title="Birch", assignment="Count.",
            status=StrandStatus.RUNNING, model=job.model, created_at=now, round=1,
        )  # fmt: skip
        session.add(assistant)
    change = Limits(deadline_at=now + timedelta(days=3), allowed_domains=["bus.example"])
    await engine.services.terms.change_limits(hold.job_id, change, engine.owner)
    async with hold.write() as (session, job):
        await route(session, hold.kit.events, job)
    settings = await hold.kit.preferences.get()
    async with hold.write() as (session, job):
        row = await session.get_one(StrandRow, assistant.id)
        await read_words(session, row, settings, step=1, now=now)
    told = await last_told(engine, hold.job_id)
    assert "changed the limits. They are now:" in told
    assert "Only these sites: bus.example." in told


async def test_a_word_that_an_assistant_never_read_binds_the_lead_from_then_on(
    engine: Engine,
) -> None:
    """The news that it came back leaves the view with the next cut, and the word must not."""
    hold = await held(engine)
    lead, now = await lead_strand(hold), engine.clock.now()
    async with hold.write() as (session, job):
        assistant = StrandRow(
            job_id=job.id, role=StrandRole.ASSISTANT, title="Birch", assignment="Count.",
            model=job.model, created_at=now, status=StrandStatus.DONE,
        )  # fmt: skip
        session.add(assistant)
        await session.flush()
        words = [
            CommandRow(
                job_id=job.id, number=number, kind=CommandKind.STEER, text=text, by="Ann", at=now,
                timing=CommandTiming.AFTER_STEP, status=CommandStatus.APPLIED, applied_at=now,
                strand_id=assistant.id,
            )
            for number, text in enumerate(("Read by Birch.", "Never read."), start=1)
        ]  # fmt: skip
        session.add_all(words)
        await session.flush()
        data = {"strand_id": assistant.id, "command_id": words[1].id}
        await hold.kit.events.append(session, job.id, "strand.returned", data, "Ann")
        agreed = await load_agreed(session, job, lead)
    assert [each.text for each in agreed.commands] == ["Never read."]
