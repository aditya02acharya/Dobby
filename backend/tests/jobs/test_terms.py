from decimal import Decimal

import pytest

from dobby.contract import (
    FINAL_STATUSES,
    ActionStatus,
    CommandCreate,
    CommandKind,
    JobStatus,
    Limits,
    Permission,
    Verb,
    VerdictCreate,
)
from dobby.core.errors import Conflict, Invalid
from dobby.store.tables import ActionRow, JobRow, OutcomeRow
from tests.support.company import MODEL, OTHER_MODEL, add_job, configure, read_job


async def test_more_money_lets_a_waiting_job_go_on(services, people, model):
    row = await add_job(
        services,
        people["Ann"],
        status=JobStatus.WAITING,
        waiting_for="limit",
        limits={"budget_usd": "1", "working_minutes": 30},
    )
    change = Limits(budget_usd=Decimal(4))
    limits = await services.terms.change_limits(row.id, change, people["Ann"])
    assert (limits.budget_usd, limits.working_minutes) == (4, 30)
    now = await read_job(services, row.id)
    assert (now.status, now.limits) == (
        JobStatus.QUEUED,
        {"budget_usd": "4", "working_minutes": 30},
    )
    changed = [e for e in await services.events.read(job_id=row.id) if e.type == "limits.changed"]
    assert changed[0].data["changes"] == [{"field": "budget_usd", "before": "1", "after": "4"}]


async def test_limits_stay_within_those_of_the_organisation(services, people, model):
    await configure(services, people["Olga"], organisation={"max_job_usd": Decimal(5)})
    row = await add_job(services, people["Ann"])
    with pytest.raises(Invalid, match="at most"):
        await services.terms.change_limits(row.id, Limits(budget_usd=Decimal(9)), people["Ann"])


async def test_forbidding_an_action_withdraws_what_waits_for_approval(services, people, model):
    row = await add_job(services, people["Ann"])
    async with services.database.session() as session:
        action = ActionRow(
            job_id=row.id,
            tool="send_email",
            verb=Verb.SHARE,
            title="Send the offer",
            destination="a@example.com",
            canonical=b'{"payload": {}}',
            fingerprint="f",
            proposed_at=services.clock.now(),
        )
        session.add(action)
    change = Limits(permissions={Verb.SHARE: Permission.DENY})
    await services.terms.change_limits(row.id, change, people["Ann"])
    async with services.database.session() as session:
        settled = await session.get_one(ActionRow, action.id)
    assert settled.status not in {ActionStatus.PROPOSED, ActionStatus.APPROVED}


async def test_changing_the_model_says_what_it_means(services, people, model):
    row = await add_job(services, people["Ann"], status=JobStatus.WAITING, waiting_for="model")
    meaning = await services.terms.change_model(row.id, OTHER_MODEL, None, people["Ann"])
    assert meaning == [
        "Second costs about 10.0 times more for the same text.",
        "The material will go to Gateway B instead of Gateway A.",
    ]
    now = await read_job(services, row.id)
    assert (now.model, now.status) == (OTHER_MODEL, JobStatus.QUEUED)
    [event] = [e for e in await services.events.read(job_id=row.id) if e.type == "model.changed"]
    assert event.data == {"from": MODEL, "to": OTHER_MODEL, "meaning": meaning}
    [decision] = (await services.jobs.detail(row.id)).decisions
    assert (decision.by, "10.0 times" in decision.rationale) == ("Ann", True)


async def test_keeping_the_model_also_answers_the_question(services, people, model):
    row = await add_job(services, people["Ann"], status=JobStatus.WAITING, waiting_for="model")
    assert await services.terms.change_model(row.id, MODEL, None, people["Ann"]) == []
    assert (await read_job(services, row.id)).status == JobStatus.QUEUED


async def test_a_model_outside_the_limits_is_refused(services, people, model):
    row = await add_job(services, people["Ann"], limits={"allowed_models": [MODEL]})
    with pytest.raises(Invalid, match="limits of this job do not permit Second"):
        await services.terms.change_model(row.id, OTHER_MODEL, None, people["Ann"])


async def test_an_ended_job_keeps_its_terms(services, people, model):
    row = await add_job(services, people["Ann"], status=JobStatus.COMPLETE)
    with pytest.raises(Conflict):
        await services.terms.change_limits(row.id, Limits(working_minutes=5), people["Ann"])


@pytest.mark.parametrize(
    "status",
    [JobStatus.RUNNING, JobStatus.WAITING, JobStatus.PAUSED, *sorted(FINAL_STATUSES)],
)
async def test_both_models_can_be_changed_at_any_time(services, people, model, status):
    """Of a job that has ended, for its next round: nothing starts, and the result stands."""
    ann = people["Ann"]
    row = await add_job(services, ann, status=status, headline="As it was")
    await services.terms.change_model(row.id, OTHER_MODEL, OTHER_MODEL, ann)
    now = await read_job(services, row.id)
    assert (now.model, now.review_model) == (OTHER_MODEL, OTHER_MODEL)
    assert (now.status, now.round, now.headline) == (status, 1, "As it was")
    if status in FINAL_STATUSES:
        revise = CommandCreate(kind=CommandKind.REVISE, text="Shorter, please.")
        await services.commands.send(row.id, revise, ann)
        now = await read_job(services, row.id)
        assert (now.model, now.status, now.round) == (OTHER_MODEL, JobStatus.QUEUED, 2)


async def test_a_verdict_is_about_the_result_there_is_now(services, people, model):
    ann = people["Ann"]
    row = await add_job(services, ann, status=JobStatus.RUNNING)
    with pytest.raises(Conflict, match="Wait until"):
        await services.verdicts.give(row.id, VerdictCreate(correct=True), ann)
    ended = await add_job(services, ann, status=JobStatus.COMPLETE)
    async with services.database.session() as session:
        session.add(
            OutcomeRow(
                job_id=ended.id,
                round=ended.round,
                status=JobStatus.COMPLETE,
                headline="Done.",
                decided_at=services.clock.now(),
            )
        )
    await services.verdicts.give(ended.id, VerdictCreate(correct=True), ann)
    await services.verdicts.give(ended.id, VerdictCreate(correct=False, note="Wrong year."), ann)
    verdict = (await services.jobs.detail(ended.id)).verdict
    assert (verdict.correct, verdict.note, verdict.by) == (False, "Wrong year.", "Ann")


async def test_what_the_person_allows_now_replaces_what_the_request_said(services, people, model):
    row = await add_job(services, people["Ann"], status=JobStatus.WAITING, waiting_for="limit")
    async with services.database.session() as session:
        (await session.get_one(JobRow, row.id)).brief_limits = [
            {"field": "budget_usd", "value": "1", "clause_id": None},
            {"field": "permissions", "value": {"share": "deny"}, "clause_id": None},
        ]
    change = Limits(budget_usd=Decimal(4), permissions={Verb.SHARE: Permission.ASK})
    limits = await services.terms.change_limits(row.id, change, people["Ann"])
    assert limits.budget_usd == 4
    assert limits.permissions[Verb.SHARE] == Permission.DENY
    assert (await read_job(services, row.id)).status == JobStatus.QUEUED
    [decision] = (await services.jobs.detail(row.id)).decisions
    assert "replace those in the brief" in decision.text


async def test_limits_do_not_forbid_the_model_the_job_works_with(services, people, model):
    row = await add_job(services, people["Ann"])
    change = Limits(allowed_models=[OTHER_MODEL])
    with pytest.raises(Invalid, match="another model for it first"):
        await services.terms.change_limits(row.id, change, people["Ann"])
    await services.terms.change_model(row.id, OTHER_MODEL, None, people["Ann"])
    limits = await services.terms.change_limits(row.id, change, people["Ann"])
    assert limits.allowed_models == [OTHER_MODEL]
