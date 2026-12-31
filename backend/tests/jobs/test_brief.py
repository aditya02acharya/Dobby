from decimal import Decimal

import pytest
from sqlalchemy import select

from dobby.contract import (
    CheckStatus,
    ClauseEdit,
    ClauseOrigin,
    JobStatus,
    Phase,
    StrandRole,
)
from dobby.core.errors import Conflict, Invalid, NotFound
from dobby.jobs.guesses import guesses_of
from dobby.store.tables import BriefRow, CheckRow, ClauseRow, JobRow, QuestionRow, StrandRow
from tests.support.company import add_job, read_job
from tests.support.points import point


@pytest.fixture
async def agreed(services, people, model):
    """A job at work, with one assumed line that is checked and one that is not."""
    row = await add_job(services, people["Ann"], status=JobStatus.RUNNING, phase=Phase.WORK)
    async with services.database.session() as session:
        clauses = [
            ClauseRow(job_id=row.id, number=1, text="Cover 2025", origin=ClauseOrigin.ASSUMED),
            ClauseRow(job_id=row.id, number=2, text="Two pages", origin=ClauseOrigin.READ),
        ]
        session.add_all(clauses)
        session.add(
            BriefRow(
                job_id=row.id,
                version=1,
                purpose="Choose",
                author="agent",
                created_at=row.created_at,
            )
        )
    return row.id, [clause.id for clause in clauses]


async def test_an_edit_makes_a_new_version_and_keeps_the_old_one(services, people, agreed):
    job_id, [first, _] = agreed
    brief = await services.briefs.edit(
        job_id, first, ClauseEdit(text=" Cover  2026 "), people["Ann"]
    )
    assert (brief.version, brief.purpose) == (2, "Choose")
    assert (brief.clauses[0].text, brief.clauses[0].origin) == ("Cover 2026", ClauseOrigin.WRITTEN)
    async with services.database.session() as session:
        versions = {
            row.version: row
            for row in await session.scalars(select(BriefRow).where(BriefRow.job_id == job_id))
        }
    assert versions[1].author == "agent"
    assert versions[2].author == "Ann"
    assert versions[2].clauses[0]["text"] == "Cover 2026"
    event = next(e for e in await services.events.read(job_id=job_id) if e.type == "brief.changed")
    assert event.data | {"changes": ["reworded"], "number": 1, "version": 2} == event.data


async def test_confirming_an_assumption_leaves_its_words(services, people, agreed):
    job_id, [first, _] = agreed
    brief = await services.briefs.edit(job_id, first, ClauseEdit(confirm=True), people["Ann"])
    line = brief.clauses[0]
    assert (line.text, line.origin) == ("Cover 2025", ClauseOrigin.CONFIRMED), "not their words"
    again = await services.briefs.edit(job_id, first, ClauseEdit(confirm=True), people["Ann"])
    assert again.version == brief.version  # nothing changed, so there is no new version


async def test_lines_are_added_and_withdrawn_but_never_lost(services, people, agreed):
    job_id, [_, second] = agreed
    added = await services.briefs.add(job_id, ClauseEdit(text="In French"), people["Ann"])
    assert [(c.number, c.text) for c in added.clauses][-1] == (3, "In French")
    withdrawn = await services.briefs.edit(job_id, second, ClauseEdit(active=False), people["Ann"])
    assert [clause.active for clause in withdrawn.clauses] == [True, False, True]
    assert withdrawn.version == 3


async def test_what_was_checked_against_other_words_must_be_checked_again(services, people, agreed):
    job_id, [first, _] = agreed
    checks = await services.checks.plan(job_id)
    affected = next(check for check in checks if check.clause_id == first)
    async with services.database.session() as session:
        row = await session.get_one(CheckRow, affected.id)
        row.status, row.basis = CheckStatus.PASSED, "as it was"
    await services.briefs.edit(job_id, first, ClauseEdit(text="Cover 2026"), people["Ann"])
    after = {check.id: check for check in await services.checks.list(job_id)}
    assert affected.id not in after or after[affected.id].status != CheckStatus.PASSED


async def test_a_brief_that_a_result_was_checked_against_is_fixed(services, people, agreed):
    job_id, [first, _] = agreed
    async with services.database.session() as session:
        (await session.get_one(JobRow, job_id)).status = JobStatus.COMPLETE
    with pytest.raises(Conflict, match="Send a revision"):
        await services.briefs.edit(job_id, first, ClauseEdit(text="Cover 2026"), people["Ann"])


async def test_a_yes_to_a_line_made_from_later_words_makes_it_the_persons_own(
    services, people, agreed
):
    """The lines of the request itself need none: whoever wrote it reads them first."""
    job_id, [_, second] = agreed
    say_yes = ClauseEdit(confirm=True)
    brief = await services.briefs.edit(job_id, second, say_yes, people["Ann"])
    assert brief.clauses[1].origin == ClauseOrigin.READ
    async with services.database.session() as session:
        (await session.get_one(ClauseRow, second)).command_id = "cmd_later"
    brief = await services.briefs.edit(job_id, second, say_yes, people["Ann"])
    assert brief.clauses[1].origin == ClauseOrigin.CONFIRMED


async def test_edits_that_make_no_sense_are_refused(services, people, agreed):
    job_id, [first, _] = agreed
    with pytest.raises(Invalid, match="needs words"):
        await services.briefs.edit(job_id, first, ClauseEdit(text="  "), people["Ann"])
    with pytest.raises(NotFound):
        await services.briefs.edit(job_id, "cls_none", ClauseEdit(confirm=True), people["Ann"])


async def ask(services, job_id: str, number: int = 1, **values: str) -> str:
    async with services.database.session() as session:
        row = point(job_id, services.clock.now(), number, **values)
        session.add(row)
    return row.id


@pytest.mark.parametrize(
    ("edit", "answer", "agreed_to"),
    [(ClauseEdit(confirm=True), "Cover 2025", True), (ClauseEdit(text="2026"), "2026", False)],
)
async def test_a_word_about_an_assumed_line_settles_what_was_guessed_about_it(
    services, people, agreed, edit, answer, agreed_to
):
    job_id, [first, second] = agreed
    guessed = await ask(services, job_id, 1, assumption="Cover 2025", clause_id=first)
    awaited = await ask(services, job_id, 2, clause_id=first)
    other = await ask(services, job_id, 3, assumption="A4", clause_id=second)
    await services.briefs.edit(job_id, first, edit, people["Ann"])
    await services.briefs.edit(job_id, second, ClauseEdit(text="Two sheets"), people["Ann"])
    async with services.database.session() as session:
        settled = await session.get_one(QuestionRow, guessed)
        assert (settled.answer, settled.agreed, settled.answered_by) == (answer, agreed_to, "Ann")
        assert (await session.get_one(QuestionRow, awaited)).is_awaited
        assert [each.question_id for each in await guesses_of(session, job_id)] == [other]


async def test_the_last_awaited_answer_lets_the_job_go_on(services, people, model):
    row = await add_job(services, people["Ann"], status=JobStatus.WAITING, waiting_for="question")
    first, second = await ask(services, row.id), await ask(services, row.id, 2)
    await ask(services, row.id, 3, assumption="2025")
    answered = await services.briefs.answer(row.id, first, " 2026 ", people["Ann"])
    assert answered.answer == "2026"
    assert (await read_job(services, row.id)).status == JobStatus.WAITING
    await services.briefs.answer(row.id, second, "2026", people["Ann"])
    assert (await read_job(services, row.id)).status == JobStatus.QUEUED


async def test_a_question_is_answered_once(services, people, model):
    row = await add_job(services, people["Ann"])
    question = await ask(services, row.id)
    await services.briefs.answer(row.id, question, "2026", people["Ann"])
    with pytest.raises(Conflict, match="Ann already answered") as refused:
        await services.briefs.answer(row.id, question, "2025", people["Olga"])
    assert refused.value.detail["answer"] == "2026"


async def test_withdrawing_a_line_that_set_a_limit_lets_the_job_go_on(services, people, agreed):
    job_id, [first, _] = agreed
    async with services.database.session() as session:
        job = await session.get_one(JobRow, job_id)
        job.brief_limits = [{"field": "budget_usd", "value": "0.10", "clause_id": first}]
        job.status, job.waiting_for = JobStatus.WAITING, "limit"
    assert (await services.policy.effective(job_id)).budget_usd == Decimal("0.10")
    await services.briefs.edit(job_id, first, ClauseEdit(active=False), people["Ann"])
    assert (await services.policy.effective(job_id)).budget_usd != Decimal("0.10")
    assert (await read_job(services, job_id)).status == JobStatus.QUEUED
    kinds = [event.type for event in await services.events.read(job_id=job_id)]
    assert "limits.changed" in kinds


async def test_rewording_a_line_does_not_hide_that_its_limit_stays(services, people, agreed):
    job_id, [first, _] = agreed
    async with services.database.session() as session:
        job = await session.get_one(JobRow, job_id)
        job.brief_limits = [{"field": "budget_usd", "value": "0.10", "clause_id": first}]
    edit = ClauseEdit(text="Spend at most $5")
    await services.briefs.edit(job_id, first, edit, people["Ann"])
    assert (await services.policy.effective(job_id)).budget_usd == Decimal("0.10")
    [decision] = (await services.jobs.detail(job_id)).decisions
    assert "The limit that line 1 set stays as it was." in decision.text


# --- Answers ------------------------------------------------------------------------------------


async def the_line(services, job_id: str, number: int = 1):
    detail = await services.jobs.detail(job_id)
    return next(line for line in detail.brief.clauses if line.number == number)


async def test_pressing_the_guess_is_a_yes_and_nothing_else(services, people, agreed):
    job_id, [first, _] = agreed
    async with services.database.session() as session:
        lead = StrandRow(
            job_id=job_id,
            role=StrandRole.LEAD,
            title="Lead",
            model="m",
            told_brief=1,
            created_at=services.clock.now(),
        )
        session.add(lead)
    guessed = await ask(services, job_id, assumption="Cover 2025.", clause_id=first)
    answered = await services.briefs.answer(job_id, guessed, "Cover 2025", people["Ann"])
    assert answered.agreed
    line = await the_line(services, job_id)
    assert (line.origin, line.text, line.changed_by) == (ClauseOrigin.CONFIRMED, "Cover 2025", [])
    async with services.database.session() as session:
        row = await session.get_one(StrandRow, lead.id)
        assert row.told_brief == 2, "a changed brief would send finished work back"


async def test_another_answer_stands_beside_the_line_it_is_about(services, people, agreed):
    job_id, [first, _] = agreed
    guessed = await ask(services, job_id, assumption="Cover 2025", clause_id=first)
    answered = await services.briefs.answer(job_id, guessed, "2026, please", people["Ann"])
    assert not answered.agreed
    line = await the_line(services, job_id)
    assert (line.text, line.origin) == ("Cover 2025", ClauseOrigin.ASSUMED), "it keeps its words"
    [later] = line.changed_by
    assert (later.command_id, later.words) == (guessed, "Which year? 2026, please")
    async with services.database.session() as session:
        assert await guesses_of(session, job_id) == []
    edit = ClauseEdit(unchanged_by=guessed)
    await services.briefs.edit(job_id, first, edit, people["Ann"])
    assert (await the_line(services, job_id)).changed_by == []


async def test_rewording_a_line_takes_in_what_was_said_about_it(services, people, agreed):
    job_id, [first, _] = agreed
    guessed = await ask(services, job_id, assumption="Cover 2025", clause_id=first)
    await services.briefs.answer(job_id, guessed, "2026", people["Ann"])
    await services.briefs.edit(job_id, first, ClauseEdit(text="Cover 2026"), people["Ann"])
    line = await the_line(services, job_id)
    assert (line.text, line.changed_by) == ("Cover 2026", [])


async def test_after_the_end_only_a_yes_is_taken(services, people, agreed):
    job_id, [first, second] = agreed
    guessed = await ask(services, job_id, 1, assumption="Cover 2025", clause_id=first)
    async with services.database.session() as session:
        row = await session.get_one(ClauseRow, second)
        row.origin = ClauseOrigin.ASSUMED
    ended = await services.gate.decide(job_id)
    assert [guess.text for guess in ended.guesses] == ["Cover 2025", "Two pages"]
    with pytest.raises(Conflict, match="Go on with this job to change it"):
        await services.briefs.answer(job_id, guessed, "2026", people["Ann"])
    await services.briefs.answer(job_id, guessed, "Cover 2025", people["Ann"])
    await services.briefs.edit(job_id, second, ClauseEdit(confirm=True), people["Ann"])
    after = await services.jobs.detail(job_id)
    assert after.status == ended.status
    assert after.outcome.guesses == []
    assert not [each for each in after.outcome.disclosures if "assumed" in each]


async def test_nobody_is_asked_about_a_line_that_was_taken_out(services, people, agreed):
    job_id, [first, _] = agreed
    question = await ask(services, job_id, clause_id=first)
    async with services.database.session() as session:
        job = await session.get_one(JobRow, job_id)
        job.status, job.waiting_for = JobStatus.WAITING, "question"
    await services.briefs.edit(job_id, first, ClauseEdit(active=False), people["Ann"])
    assert (await services.jobs.detail(job_id)).questions == []
    assert (await read_job(services, job_id)).status == JobStatus.QUEUED
    with pytest.raises(Conflict, match="no longer stands"):
        await services.briefs.answer(job_id, question, "2026", people["Ann"])
    await services.briefs.edit(job_id, first, ClauseEdit(active=True), people["Ann"])
    assert [each.id for each in (await services.jobs.detail(job_id)).questions] == [question]
