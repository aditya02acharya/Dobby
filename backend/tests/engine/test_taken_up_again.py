"""A job that starts from its records again, in the middle of its work, as after an upgrade."""

from datetime import timedelta

import pytest
from sqlalchemy import delete

from dobby.contract import (
    ActionDecision,
    ActionStatus,
    Check,
    CheckMethod,
    CheckStatus,
    CommandKind,
    JobStatus,
    Verb,
)
from dobby.core.tokens import text_tokens
from dobby.engine.stand_of_work import Known, accepted, done_outside, fitted, gaps
from dobby.store.tables import ActionRow, CutRow
from tests.support.rows import MOMENT
from tests.support.smtp import MailServer

from .harness import Engine
from .script import Script, is_met, use, writes
from .test_judged_again import FILE, not_met
from .test_whole_jobs import GOOD, substantial, writes_then_submits

SECOND = f"{GOOD} They are counted by the auditor."


def email(request, terms=""):
    to = ["ann@example.com"]
    return use(request, "propose_email", to=to, subject="Buses", body="104", terms=terms)


async def approve(engine: Engine, job_id: str) -> None:
    [action] = await engine.services.actions.of_job(job_id)
    yes = ActionDecision(approve=True, fingerprint=action.fingerprint)
    await engine.services.actions.decide(action.id, yes, engine.owner)


async def test_it_neither_sends_again_nor_repairs_what_is_repaired(
    engine: Engine, script: Script, mail: MailServer
) -> None:
    """Between the repair and its check it starts anew, after a word about something else."""
    openings = []

    def work(request):
        if "Already done outside" in request.told:
            openings.append(request.told)
            if request.results("propose_email"):
                return use(request, "submit")
            return email(request, "None.")  # as an agent does that reads its brief afresh
        if not request.results("propose_email"):
            return email(request)
        if not request.results("write_deliverable"):
            return writes(request, GOOD, FILE)
        if "Checks found" not in request.told:
            return use(request, "submit")
        if len(request.results("write_deliverable")) == 1:
            return writes(request, SECOND, FILE)
        if not request.results("open_point"):
            why = "Nothing says it."
            return use(request, "open_point", question="Which year?", why=why, changes="result")
        return use(request, "submit")

    script.triage = substantial()
    script.work = work
    script.review = lambda r: is_met(r) if "auditor" in r.last_user else not_met(r)
    engine.start()
    job_id = await engine.add_job()
    await engine.until_status(job_id, JobStatus.WAITING)
    await approve(engine, job_id)

    async def asks() -> bool:
        job = await engine.job(job_id)
        return job.status == JobStatus.WAITING and job.waiting_for == "question"

    await engine.until(asks, "the question after the repair")
    assert len(mail.messages) == 1
    await engine.stop()
    async with engine.services.database.session() as session:
        await session.execute(delete(CutRow).where(CutRow.job_id == job_id))
    engine.clock.advance(60)
    [question] = await engine.questions(job_id)
    await engine.services.briefs.answer(job_id, question.id, "2026", engine.owner)
    engine.start()

    outcome = await engine.until_done(job_id)
    assert outcome.status == JobStatus.COMPLETE, outcome
    assert len(mail.messages) == 1
    [action] = await engine.services.actions.of_job(job_id)
    assert action.status == ActionStatus.CONFIRMED
    assert "(UTC): Email 'Buses' to ann@example.com\n" in openings[0]
    found = "Requirement 1, before the last change; not checked again yet: "
    assert found in openings[0]
    [cut] = [each for each in await engine.rows(CutRow, job_id) if each.number == 1]
    assert cut.reason == "start"
    assert "what was done outside" in {part["what"] for part in cut.parts}


async def test_a_new_round_does_not_send_the_letter_of_the_last_one(
    engine: Engine, script: Script, mail: MailServer
) -> None:
    def work(request):
        if not request.results("propose_email"):
            return email(request)
        return writes_then_submits()(request)

    script.work = work
    engine.start()
    job_id = await engine.add_job()
    await engine.until_status(job_id, JobStatus.WAITING)
    await approve(engine, job_id)
    assert (await engine.until_done(job_id)).status == JobStatus.COMPLETE
    engine.clock.advance(3600)
    await engine.tell(job_id, CommandKind.REVISE, "Name the year too.")

    async def second_ended() -> bool:
        job = await engine.job(job_id)
        return job.round == 2 and job.status == JobStatus.COMPLETE

    await engine.until(second_ended, "the second round")
    assert len(mail.messages) == 1
    assert len(await engine.services.actions.of_job(job_id)) == 1


# --- what the checks found ----------------------------------------------------------------------


class File:
    filename, current_version = "a.md", 2


def check(status: CheckStatus, **more) -> Check:
    return Check(
        id="chk_1",
        name="No placeholder",
        method=CheckMethod.CODE,
        status=status,
        summary="A placeholder: TBD.",
        deliverable_id="del_1",
        **more,
    )


@pytest.mark.parametrize(
    ("found", "lines"),
    [
        (
            check(CheckStatus.FAILED, version=2),
            ["- No placeholder in a.md: A placeholder: TBD."],
        ),
        (
            check(CheckStatus.STALE, version=1, was=CheckStatus.FAILED),
            [
                "- No placeholder in a.md, of version 1; version 2 is not checked yet: "
                "A placeholder: TBD."
            ],
        ),
        (
            check(CheckStatus.STALE, version=2, was=CheckStatus.FAILED),
            [
                "- No placeholder in a.md, before the last change; not checked again yet: "
                "A placeholder: TBD."
            ],
        ),
        (check(CheckStatus.STALE, version=1, was=CheckStatus.PASSED), []),
        (check(CheckStatus.STALE, version=1), []),
        (check(CheckStatus.PASSED, version=2), []),
    ],
)
def test_a_finding_says_which_work_it_is_about(found: Check, lines: list[str]) -> None:
    assert gaps([found], {"del_1": File()}) == lines  # ty: ignore[invalid-argument-type]


def test_where_there_is_little_room_what_is_true_now_stays() -> None:
    found = [
        check(CheckStatus.FAILED, version=2),
        *[check(CheckStatus.STALE, version=1, was=CheckStatus.FAILED)] * 9,
    ]
    lines = gaps(found, {"del_1": File()})  # ty: ignore[invalid-argument-type]
    text = fitted(Known("gaps", lines, "checks"), 40)
    assert "- No placeholder in a.md: A placeholder: TBD." in text
    assert "9 earlier" in text


def test_many_letters_do_not_fill_the_view_of_a_small_model() -> None:
    rows = [
        ActionRow(
            job_id="job_1",
            tool="email",
            verb=Verb.SHARE,
            canonical=b"",
            fingerprint="",
            proposed_at=MOMENT,
            status=ActionStatus.CONFIRMED,
            title=f"Email “Buses” to person{n}@example.com",
            destination=f"person{n}@example.com",
            finished_at=MOMENT + timedelta(minutes=n),
        )
        for n in range(200)
    ]
    text = done_outside(rows, "UTC", 8_000)
    assert text_tokens(text) <= 800
    assert "person199@" in text
    assert "earlier: recall actions]" in text


def test_what_a_person_accepted_stays_accepted_until_it_is_looked_at_again() -> None:
    waived = check(CheckStatus.STALE, was=CheckStatus.WAIVED, waived_by="Ann")
    lines = accepted([waived], {"del_1": File()})  # ty: ignore[invalid-argument-type]
    assert lines == ["- No placeholder in a.md, accepted by Ann"]
