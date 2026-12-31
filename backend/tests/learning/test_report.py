from datetime import timedelta
from decimal import Decimal

import pytest

from dobby.contract import (
    ActionStatus,
    JobStatus,
    KeptAbout,
    StrandRole,
    Verb,
)
from dobby.learning.statistics import sign_test, wilson
from dobby.store.tables import (
    ActionRow,
    JobBudgetRow,
    KeptRow,
    OutcomeRow,
    StrandRow,
    TrialRow,
    VerdictRow,
)
from tests.support.company import MODEL, OTHER_MODEL, add_job
from tests.support.points import point
from tests.support.rows import MOMENT


async def judged(services, person, status: JobStatus, correct: bool | None, **changes):
    now = services.clock.now()
    job = await add_job(services, person, status=status, finished_at=now, **changes)
    async with services.database.session() as session:
        session.add(JobBudgetRow(job_id=job.id, spent_usd=Decimal("0.50"), unknown_calls=1))
        outcome = OutcomeRow(job_id=job.id, round=1, status=status, headline="x", decided_at=now)
        session.add(outcome)
        await session.flush()
        if correct is not None:
            session.add(
                VerdictRow(job_id=job.id, outcome_id=outcome.id, correct=correct, by="Ann", at=now)
            )
    return job


async def test_without_verdicts_nothing_is_claimed(services, people):
    for _ in range(25):
        await judged(services, people["Ann"], JobStatus.COMPLETE, None)
    report = await services.learning_reports.current()
    assert (report.checked_jobs, report.verified_completion) == (0, [])
    assert report.cost_per_verified_usd is None
    assert "Too little evidence to judge: 0 of 25" in report.notes[0]


async def test_one_verdict_is_told_in_the_singular(services, people):
    await judged(services, people["Ann"], JobStatus.COMPLETE, True)
    report = await services.learning_reports.current()
    assert "Of 1 job called complete and then judged, 1 was right." in report.notes


async def test_a_few_verdicts_are_counts_and_not_a_rate(services, people):
    ann = people["Ann"]
    for status, correct in (
        (JobStatus.COMPLETE, True),
        (JobStatus.COMPLETE, False),
        (JobStatus.BLOCKED, False),
        (JobStatus.BLOCKED, True),
        (JobStatus.CANCELLED, None),
        (JobStatus.RUNNING, None),
    ):
        await judged(services, ann, status, correct, working_seconds=600)
    report = await services.learning_reports.current()
    everything = report.verified_completion[0]
    assert (everything.label, everything.successes, everything.total) == ("All work", 1, 4)
    assert not everything.enough
    assert everything.low is everything.high is None
    assert (report.confident_errors, report.needless_refusals) == (1, 1)
    assert report.cost_per_verified_usd == Decimal("2.00"), "failures are paid for as well"
    assert report.median_minutes == 10
    assert any("4 model calls is not known" in note for note in report.notes)


async def test_a_result_counts_for_the_model_that_made_it(services, people):
    """Somebody has already chosen another one for the next round."""
    job = await judged(services, people["Ann"], JobStatus.COMPLETE, True, model=OTHER_MODEL)
    async with services.database.session() as session:
        lead = StrandRow(
            job_id=job.id, role=StrandRole.LEAD, title="Lead", model=MODEL, created_at=MOMENT
        )
        session.add(lead)
    report = await services.learning_reports.current()
    assert [rate.model for rate in report.verified_completion] == ["", MODEL]


async def test_enough_verdicts_give_an_interval(services, people):
    for number in range(20):
        await judged(services, people["Ann"], JobStatus.COMPLETE, number > 1)
    report = await services.learning_reports.current()
    everything, by_model = report.verified_completion[:2]
    assert everything.enough
    assert (round(everything.low, 2), round(everything.high, 2)) == (0.70, 0.97)
    assert (everything.model, everything.deliverable_kind) == ("", "")
    assert (by_model.label, by_model.model, by_model.deliverable_kind) == (MODEL, MODEL, "")
    assert not any("Too little" in note for note in report.notes)


async def test_interruptions_are_questions_and_decisions(services, people):
    job = await judged(services, people["Ann"], JobStatus.COMPLETE, True)
    now = services.clock.now()
    decided = (
        (ActionStatus.CONFIRMED, people["Pat"].id),
        (ActionStatus.DENIED, people["Pat"].id),
        (ActionStatus.CONFIRMED, None),  # allowed by policy, so nobody was asked
    )
    noted = point(
        job.id, now, 2, asked=False
    )  # it stands on the job's page, and nobody had to stop for it
    async with services.database.session() as session:
        session.add_all([point(job.id, now), noted])
        for number, (status, by) in enumerate(decided):
            session.add(
                ActionRow(
                    job_id=job.id, tool="propose_email", verb=Verb.SHARE, title="Mail",
                    destination="a@b.example", canonical=b"{}", fingerprint=str(number),
                    status=status, decided_by_id=by, proposed_at=now,
                )
            )  # fmt: skip
    report = await services.learning_reports.current()
    assert report.interruptions_per_job == 3
    assert report.approval_rate is None
    assert any("Only 2 actions" in note for note in report.notes)


async def test_only_what_belongs_to_the_finished_result_counts(services, people):
    now = services.clock.now()
    revised = await judged(services, people["Ann"], JobStatus.COMPLETE, False)
    running = await judged(services, people["Ann"], JobStatus.RUNNING, None)
    async with services.database.session() as session:
        session.add(
            OutcomeRow(
                job_id=revised.id, round=2, status=JobStatus.COMPLETE, headline="Better",
                decided_at=now + timedelta(minutes=1),
            )
        )  # fmt: skip
        session.add(point(running.id, now))
    report = await services.learning_reports.current()
    assert (report.checked_jobs, report.confident_errors) == (0, 0), "nobody judged the new result"
    assert report.interruptions_per_job == 0, "the other job is not finished"


async def test_the_improver_is_judged_by_what_its_sentences_proved(services):
    now = services.clock.now()
    async with services.database.session() as session:
        kept = KeptRow(
            person_id=None, by="Olga", text="x", about=KeptAbout.METHOD, suggested_by="learn@1",
            created_at=now, updated_at=now,
        )  # fmt: skip
        session.add(kept)
        await session.flush()
        for subject, conclusion, status in (
            (kept.id, "better", "done"),
            (kept.id, "", "running"),
            ("improver:learn@2:vat", "insufficient evidence", "done"),
            ("improver:learn@2:date", "better", "done"),
            ("prompt:lead@2", "better", "done"),
        ):
            session.add(
                TrialRow(
                    subject=subject,
                    model="m",
                    at=now,
                    status=status,
                    conclusion=conclusion,
                    cases=0 if status == "running" else 12,
                )
            )
    report = await services.learning_reports.current()
    assert [(rate.label, rate.successes, rate.total) for rate in report.improver] == [
        ("learn@1, suggestions from real jobs", 1, 1),
        ("learn@2, same problems for every version", 1, 2),
    ]
    assert [(rate.version, rate.on) for rate in report.improver] == [
        ("learn@1", "suggestions from real jobs"),
        ("learn@2", "same problems for every version"),
    ]


def test_intervals_and_the_sign_test():
    assert wilson(0, 0) == (0, 1)
    low, high = wilson(10, 10)
    assert low == pytest.approx(0.7225, abs=1e-4)
    assert high == pytest.approx(1)
    assert wilson(50, 100) == pytest.approx((0.4038, 0.5962), abs=1e-4)
    assert sign_test(5, 0) == 1 / 32
    assert sign_test(0, 0) == 1
    assert sign_test(8, 2) == pytest.approx(56 / 1024)
