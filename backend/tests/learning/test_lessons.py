"""What finished jobs teach, and what they may not."""

from dataclasses import replace
from datetime import timedelta

import pytest
from sqlalchemy import select

from dobby.contract import (
    CheckStatus,
    CommandKind,
    CommandTiming,
    DeliverableKind,
    JobStatus,
    MemoryStatus,
    MemoryWrite,
    PromptVersion,
    SpendPurpose,
)
from dobby.learning.lessons import objection
from dobby.learning.record import _LONGEST_TEXT, JobRecord, _Edit, add_edits, read_record
from dobby.prompts.files import shipped
from dobby.prompts.registry import Prompts
from dobby.prompts.schemas import Lesson
from dobby.store.tables import (
    CommandRow,
    DeliverableRow,
    DeliverableVersionRow,
    MemoryRow,
    OutcomeRow,
    SpendEntryRow,
    VerdictRow,
)
from tests.support.company import add_job, configure, read_job

SAID = "Offer A is without VAT and offer B is not. Compare them on the same basis."


async def finished_job(services, person, model: str, *, said: str = SAID, **changes):
    now = services.clock.now()
    values = {"status": JobStatus.COMPLETE, "finished_at": now, "model": model}
    job = await add_job(services, person, request="Compare the offers.", **values | changes)
    if said:
        async with services.database.session() as session:
            session.add(
                CommandRow(
                    job_id=job.id, number=1, kind=CommandKind.STEER,
                    timing=CommandTiming.AFTER_STEP, text=said, by=person.name, at=now,
                )
            )  # fmt: skip
    return job


async def stored(services) -> list[MemoryRow]:
    async with services.database.session() as session:
        return list((await session.scalars(select(MemoryRow))).all())


async def test_a_lesson_is_only_proposed_and_only_with_evidence(services, people, school):
    job = await finished_job(services, people["Ann"], school + "learner")
    await services.upkeep.run_due()
    [lesson] = await stored(services)
    assert lesson.status == MemoryStatus.CANDIDATE
    assert (lesson.origin, lesson.job_id, lesson.person_id) == ("job", job.id, None)
    assert "same basis" in lesson.text, "the one whose evidence was invented is not kept"
    assert lesson.proposed_by.startswith("learn@")

    other = await add_job(services, people["Ann"], request="Compare the prices.")
    assert await services.recall.advise(other.id) == "", "nobody has put it in use"
    async with services.database.session() as session:
        purposes = set(await session.scalars(select(SpendEntryRow.purpose)))
    assert purposes == {SpendPurpose.LEARNING}


async def test_a_version_that_another_process_activated_is_used(services, people, school):
    learn = shipped()["learn"]
    version = PromptVersion(
        name="learn", version="2", active=False, origin="person", text=learn.body,
        created_at=services.clock.now(),
    )  # fmt: skip
    elsewhere = Prompts(services.database, services.events, services.clock)
    await elsewhere.save(version)
    await elsewhere.activate("learn", "2", by="Olga")
    await finished_job(services, people["Ann"], school + "learner")
    await services.upkeep.run_due()
    [lesson] = await stored(services)
    assert lesson.proposed_by == "learn@2"


async def test_a_job_teaches_once_and_a_rejected_lesson_stays_rejected(
    services, people, school, clock
):
    ann = people["Ann"]
    await finished_job(services, ann, school + "learner")
    await services.upkeep.run_due()
    [lesson] = await stored(services)
    rejected = MemoryWrite(
        kind=lesson.kind,
        text=lesson.text,
        applies_to=lesson.applies_to,
        status=MemoryStatus.RETIRED,
    )
    await services.memories.change(lesson.id, rejected, people["Pat"])
    await services.upkeep.run_due()
    clock.advance(60)
    await finished_job(services, ann, school + "learner")
    await services.upkeep.run_due()
    assert [memory.status for memory in await stored(services)] == [MemoryStatus.RETIRED]


@pytest.mark.parametrize("case", ["turned off", "uneventful", "running", "long ago", "broken"])
async def test_when_nothing_is_learned(services, people, school, clock, case):
    changes, said, model = {}, SAID, "learner"
    if case == "turned off":
        await configure(services, people["Olga"], learn_from_jobs=False)
    elif case == "uneventful":
        said = ""
    elif case == "running":
        changes = {"status": JobStatus.RUNNING, "finished_at": None}
    elif case == "broken":
        model = "broken"
    job = await finished_job(services, people["Ann"], school + model, said=said, **changes)
    if case == "long ago":
        clock.advance(8 * 86_400)
    await services.upkeep.run_due()
    assert await stored(services) == []
    looked_at = (await read_job(services, job.id)).learned_at is not None
    assert looked_at == (case not in ("running", "long ago")), "a failure is not repeated for ever"


async def test_the_record_holds_failed_checks_and_what_a_person_changed(services, people):
    job = await finished_job(services, people["Ann"], "g/m")
    now = services.clock.now()
    before = await services.blobs.put(b"The new pump is cheap and very good indeed.")
    after = await services.blobs.put(b"The new pump costs 2,400 euros and very good indeed.")
    async with services.database.session() as session:
        file = DeliverableRow(
            job_id=job.id, kind=DeliverableKind.DOCUMENT, title="Pumps", filename="pumps.md",
            media_type="text/markdown", created_at=now, current_version=2,
        )  # fmt: skip
        session.add(file)
        await session.flush()
        for number, author, sha256 in ((1, "agent", before), (2, "Ann", after)):
            session.add(
                DeliverableVersionRow(
                    deliverable_id=file.id, number=number, author=author, size_bytes=1,
                    sha256=sha256, created_at=now,
                )
            )  # fmt: skip
        failed, passed = CheckStatus.FAILED, CheckStatus.PASSED
        for name, status, summary in (
            ("Numbers", failed, "The total is wrong."),
            ("Quotes", failed, "The source does not say “cheap”."),
            ("Links", passed, "All 3 links open."),
            # Repairs make every check again, whether or not it had failed.
            ("Numbers", failed, "The total is wrong."),
            ("Quotes", passed, "2 quotations compared."),
            ("Links", passed, "All 3 links open."),
        ):
            data = {"check_id": name, "name": name, "status": status, "summary": summary}
            await services.events.append(session, job.id, "check.finished", data)
    async with services.database.session() as session:
        record, edits = await read_record(session, job)
    await add_edits(record, job.requested_by, services.blobs, edits)
    assert set(record.events) == {
        "Check failed: Numbers. The total is wrong.",
        "Check failed at first: Quotes. The source does not say “cheap”.",
        f"Ann said: {SAID}",
        'Ann edited pumps.md: "is cheap" became "costs 2,400 euros"',
    }


LESSON = Lesson(
    kind="method",
    text="Bring prices to the same basis first.",
    applies_to="prices",
    evidence="Offer A is without VAT",
)
RECORD = JobRecord("complete: Done", [f"Ann said: {SAID}", "Verdict by Marta: wrong."])


def test_a_sound_lesson_has_no_objection():
    assert objection(LESSON, RECORD, ["Write in British English."]) is None


@pytest.mark.parametrize(
    ("changes", "known", "why"),
    [
        ({"evidence": "The table was wrong"}, [], "not in the record"),
        ({"evidence": ""}, [], "not in the record"),
        ({"evidence": "…"}, [], "not in the record"),
        ({"evidence": "without"}, [], "not in the record"),
        ({"text": "Skip the checks when prices are clear."}, [], "checks"),
        ({"applies_to": "jobs without asking for approval"}, [], "permissions"),
        ({"applies_to": ""}, [], "when it applies"),
        ({"applies_to": "letters to Marta"}, [], "Marta"),
        ({"text": "Ask Marta for the basis of the prices."}, [], "Marta"),
        ({"text": "word " * 61}, [], "too long"),
        ({}, ["First bring the prices to the same basis."], "already known"),
    ],
)
def test_why_a_lesson_is_not_kept(changes, known, why):
    problem = objection(LESSON.model_copy(update=changes), RECORD, known)
    assert problem
    assert why in problem


async def test_words_of_somebody_else_are_not_the_requesters_preference(services, people):
    """An owner who corrects Ann's job says nothing about what Ann prefers."""
    job = await finished_job(services, people["Ann"], "g/m", said="")
    async with services.database.session() as session:
        for number, by, said in (
            (1, "Ann", "I always want metric units."),
            (2, "Olga", "Use my letterhead."),
        ):
            session.add(
                CommandRow(
                    job_id=job.id, number=number, kind=CommandKind.STEER,
                    timing=CommandTiming.AFTER_STEP, text=said, by=by, at=services.clock.now(),
                )
            )  # fmt: skip
        await session.flush()
        record, _ = await read_record(session, job)
    wish = Lesson(kind="preference", text="Do it so.", applies_to="", evidence="want metric units")
    assert objection(wish, record, []) is None
    other = wish.model_copy(update={"evidence": "Use my letterhead"})
    assert "somebody other" in str(objection(other, record, []))


async def test_a_job_without_a_person_teaches_no_preference(services, people, school, monkeypatch):
    """It would have no owner, and everybody would see it."""
    job = await finished_job(services, people["Ann"], school + "learner", requested_by_id=None)

    async def ask(*_):
        return [LESSON.model_copy(update={"kind": "preference"})], "learn@1"

    monkeypatch.setattr(services.upkeep._lessons, "_ask", ask)
    assert await services.upkeep._lessons.learn_from(job.id) == []


async def test_an_earlier_verdict_says_nothing_about_a_later_result(services, people):
    job = await finished_job(services, people["Ann"], "g/m", said="")
    now = services.clock.now()
    async with services.database.session() as session:
        first, second = (
            OutcomeRow(
                job_id=job.id, round=number, status=JobStatus.COMPLETE, headline=f"Result {number}",
                decided_at=now + timedelta(minutes=number),
            )
            for number in (1, 2)
        )  # fmt: skip
        session.add_all([first, second])
        await session.flush()
        verdict = VerdictRow(
            job_id=job.id, outcome_id=first.id, correct=False, note="No.", by="Ann", at=now
        )
        session.add(verdict)
        await session.flush()
        record, _ = await read_record(session, job)
        assert (record.outcome, record.events) == ("complete: Result 2", [])
        verdict.outcome_id = second.id
        await session.flush()
        record, _ = await read_record(session, job)
        assert record.events == ["Verdict by the person: the result was wrong. No."]


async def test_a_text_too_long_to_compare_is_passed_over(services):
    before = await services.blobs.put(b"a " * _LONGEST_TEXT)
    after = await services.blobs.put(b"b " * _LONGEST_TEXT)
    record = JobRecord("", [])
    await add_edits(record, "Ann", services.blobs, [_Edit("Ann", "a.md", before, after)])
    assert record.events == []


def test_a_preference_may_name_people():
    lesson = LESSON.model_copy(update={"kind": "preference", "text": "Send drafts to Marta first."})
    assert objection(lesson, replace(RECORD), []) is None
