import asyncio
from datetime import timedelta

import pytest

from dobby.actions.executors import EffectFailed, EffectUnknown, Finding, Verification
from dobby.actions.replies import reply
from dobby.contract import (
    ActionStatus,
    CommandKind,
    Effect,
    JobStatus,
    Permission,
    PersonWrite,
    Role,
)
from dobby.core.errors import Conflict, Forbidden
from dobby.store.tables import ActionRow, JobGrantRow, JobRow, PersonRow
from tests.support.points import point
from tests.support.rows import MOMENT

from .conftest import change, new_ledger, permit, set_action, set_job
from .test_ledger import ASK, a_figure, tell, yes


@pytest.fixture
async def approved(actions, job, ann):
    action = await actions.propose(job, "parcel", ASK)
    return await actions.decide(action.id, yes(action), ann)


async def test_two_workers_racing_carry_it_out_once(services, policy, parcel, approved):
    workers = [new_ledger(services, policy, parcel) for _ in range(4)]
    results = await asyncio.gather(*(worker.run(approved.id) for worker in workers))
    assert len(parcel.sent) == 1
    assert ActionStatus.CONFIRMED in {result.status for result in results}
    assert all(r.status in {ActionStatus.CONFIRMED, ActionStatus.EXECUTING} for r in results)


async def test_an_approval_cannot_be_used_for_swapped_bytes(services, actions, parcel, approved):
    """As if somebody had changed the row between the approval and the execution."""
    async with services.database.session() as session:
        row = await session.get_one(ActionRow, approved.id)
        row.canonical = row.canonical.replace(b"bob@", b"eve@")
    result = await actions.run(approved.id)
    assert result.status == ActionStatus.VOIDED
    assert parcel.sent == []


@pytest.mark.parametrize("field", ["destination", "preview", "terms", "title"])
async def test_what_was_displayed_is_bound_too(services, actions, parcel, approved, field):
    await set_action(services, approved.id, **{field: "something else"})
    assert (await actions.run(approved.id)).status == ActionStatus.VOIDED
    assert parcel.sent == []


async def test_a_changed_definition_ends_the_approval(actions, parcel, approved):
    parcel.definition = "v2"
    result = await actions.run(approved.id)
    assert (result.status, result.receipt) == (
        ActionStatus.VOIDED,
        "What a parcel is has changed.",
    )
    assert "nothing happened" in reply(result)
    assert parcel.sent == []


async def test_an_unused_approval_expires(actions, parcel, approved, clock):
    clock.advance(25 * 3600)
    assert (await actions.run(approved.id)).status == ActionStatus.EXPIRED
    assert parcel.sent == []


async def test_permission_withdrawn_after_the_approval_stops_it(
    services, actions, parcel, approved
):
    await permit(services, share=Permission.DENY)
    assert (await actions.run(approved.id)).status == ActionStatus.VOIDED
    assert parcel.sent == []


@pytest.mark.parametrize("how", ["grant", "role", "removed"])
async def test_an_approver_who_may_no_longer_approve(
    services, actions, parcel, job, ann, approved, how, clock
):
    clock.advance(23 * 3600)
    if how == "role":
        await change(services, PersonRow, ann.id, role=Role.VIEWER)
    else:
        async with services.database.session() as session:
            row = (
                await session.get_one(PersonRow, ann.id)
                if how == "removed"
                else await session.get_one(JobGrantRow, (job, ann.id))
            )
            await session.delete(row)
    result = await actions.run(approved.id)
    assert result.status == ActionStatus.PROPOSED  # the same content waits for somebody else
    assert result.exposure == ["Ann approved this earlier and may no longer do so."]
    assert result.expires_at == clock.now() + timedelta(days=7)
    assert parcel.sent == []

    [owner, *_] = await services.people.everyone()
    await actions.decide(result.id, yes(result), owner)
    assert (await actions.run(result.id)).status == ActionStatus.CONFIRMED


@pytest.mark.parametrize("status", [JobStatus.CANCELLED, JobStatus.COMPLETE])
async def test_an_ended_job_does_nothing_more(services, actions, parcel, job, approved, status):
    await set_job(services, job, status=status)
    assert (await actions.run(approved.id)).status == ActionStatus.VOIDED
    assert parcel.sent == []


async def test_a_cancel_that_the_engine_has_not_seen_yet_counts(
    services, actions, parcel, job, approved
):
    await tell(services, job, CommandKind.CANCEL)
    assert (await actions.run(approved.id)).status == ActionStatus.VOIDED
    assert parcel.sent == []


async def test_a_paused_job_keeps_its_approval(services, actions, parcel, job, approved):
    await set_job(services, job, status=JobStatus.PAUSED)
    assert (await actions.run(approved.id)).status == ActionStatus.APPROVED
    assert parcel.sent == []
    await set_job(services, job, status=JobStatus.RUNNING)
    assert (await actions.run(approved.id)).status == ActionStatus.CONFIRMED


async def test_reading_more_after_an_automatic_approval_asks_after_all(
    services, actions, parcel, job
):
    await permit(services, share=Permission.ALLOW)
    action = await actions.propose(job, "parcel", ASK)
    await set_job(services, job, read_private=True, read_untrusted=True)
    result = await actions.run(action.id)
    assert (result.status, result.decided_by) == (ActionStatus.PROPOSED, None)
    assert "a person has to decide" in result.exposure[0]
    assert parcel.sent == []


async def test_figures_older_than_allowed_end_the_approval(
    services, actions, parcel, job, approved, clock
):
    now = clock.now()
    async with services.database.session() as session:
        await a_figure(session, job, 1, now - timedelta(days=31))
        settings = await services.preferences.get()
    settings.defaults.freshness_days = 30
    await services.preferences.put(settings, "Owner")
    result = await actions.run(approved.id)
    assert (result.status, result.receipt) == (
        ActionStatus.VOIDED,
        "The figures in it are older than the 30 days you allow. Read the sources again and "
        "propose it anew.",
    )
    assert parcel.sent == []
    # Proposing it anew is a new action, and not the one that was ended.
    assert (await actions.propose(job, "parcel", ASK)).id != approved.id


async def test_a_guess_that_came_after_an_automatic_approval_asks_after_all(
    services, actions, parcel, job
):
    await permit(services, share=Permission.ALLOW)
    action = await actions.propose(job, "parcel", ASK)
    async with services.database.session() as session:
        session.add(point(job, MOMENT, assumption="It goes to Bob", changes=Effect.RECIPIENT))
    assert (await actions.run(action.id)).status == ActionStatus.PROPOSED
    assert parcel.sent == []


# --- How an effect ends --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (EffectFailed("The address does not exist."), ActionStatus.FAILED),
        (EffectUnknown("The line went dead."), ActionStatus.UNKNOWN),
        (RuntimeError("a bug"), ActionStatus.UNKNOWN),
        (TimeoutError(), ActionStatus.UNKNOWN),
    ],
)
async def test_only_a_certain_failure_is_called_one(actions, parcel, approved, error, status):
    parcel.error = error
    assert (await actions.run(approved.id)).status == status
    await actions.run(approved.id)
    assert len(parcel.sent) == 1  # never repeated, whatever happened


async def test_an_executor_that_can_look_settles_the_doubt(actions, parcel, approved):
    parcel.error = EffectUnknown("The line went dead.")
    parcel.found = Verification(Finding.HAPPENED, "It is on the page.")
    result = await actions.run(approved.id)
    assert (result.status, result.receipt) == (ActionStatus.CONFIRMED, "It is on the page.")
    assert len(parcel.sent) == 1


async def test_hidden_characters_in_a_receipt_are_written_out(actions, parcel, approved):
    parcel.receipt = "Signed\x00for \u202eAnn"
    result = await actions.run(approved.id)
    assert (result.status, result.receipt) == (
        ActionStatus.CONFIRMED,
        "Signed[U+0000]for [U+202E]Ann",
    )


async def test_asking_twice_in_one_process_waits_for_the_same_effect(actions, parcel, approved):
    results = await asyncio.gather(*(actions.run(approved.id) for _ in range(3)))
    assert {result.status for result in results} == {ActionStatus.CONFIRMED}
    assert len(parcel.sent) == 1


async def test_stopping_between_the_claim_and_the_effect(actions, parcel, job, approved):
    """Whoever stores `executing` goes through with it. Otherwise nobody would ever know."""
    record = actions._record
    say = record.say

    async def say_and_stop(session, row, event, actor="engine"):
        await say(session, row, event, actor)
        if event == "action.started":
            running.cancel()

    record.say = say_and_stop
    running = asyncio.create_task(actions.run(approved.id))
    with pytest.raises(asyncio.CancelledError):
        await running
    await actions.close()
    [action] = await actions.of_job(job)
    assert (action.status, len(parcel.sent)) == (ActionStatus.CONFIRMED, 1)


async def test_stopping_the_job_does_not_lose_an_effect_under_way(actions, parcel, job, approved):
    parcel.may_finish = asyncio.Event()
    running = asyncio.create_task(actions.run(approved.id))
    await parcel.began.wait()
    running.cancel()
    with pytest.raises(asyncio.CancelledError):
        await running
    parcel.may_finish.set()
    await actions.close()
    [action] = await actions.of_job(job)
    assert action.status == ActionStatus.CONFIRMED
    assert len(parcel.sent) == 1


# --- After a crash --------------------------------------------------------------------------------


@pytest.fixture
async def interrupted(services, approved):
    """A worker died after `executing` was committed. Whether it had an effect is anyone's guess."""
    await set_action(services, approved.id, status=ActionStatus.EXECUTING)
    return approved


async def test_a_crash_leaves_a_question_and_no_second_attempt(
    services, policy, parcel, job, interrupted
):
    restarted = new_ledger(services, policy, parcel)
    [action] = await restarted.reconcile(job)
    assert action.status == ActionStatus.UNKNOWN
    assert "may or may not have happened" in reply(action)
    assert (await restarted.run(action.id)).status == ActionStatus.UNKNOWN
    assert parcel.sent == []


async def test_a_crash_in_an_ended_job_is_settled_by_housekeeping(
    services, actions, job, interrupted, clock
):
    """No worker takes over a job that has ended, and only an `unknown` one can be settled."""
    await set_job(services, job, status=JobStatus.CANCELLED)
    await set_action(services, interrupted.id, started_at=clock.now())
    await actions.expire()
    [action] = await actions.of_job(job)
    assert action.status == ActionStatus.EXECUTING  # it may still be under way
    clock.advance(3600)
    await actions.expire()
    [action] = await actions.of_job(job)
    assert action.status == ActionStatus.UNKNOWN


async def test_after_a_crash_the_executor_may_find_out(services, policy, parcel, job, interrupted):
    parcel.found = Verification(Finding.DID_NOT_HAPPEN, "There is no such parcel.")
    [action] = await new_ledger(services, policy, parcel).reconcile(job)
    assert (action.status, action.receipt) == (ActionStatus.FAILED, "There is no such parcel.")


async def test_the_worker_that_is_still_busy_is_not_called_crashed(actions, parcel, job, approved):
    parcel.may_finish = asyncio.Event()
    running = asyncio.create_task(actions.run(approved.id))
    await parcel.began.wait()
    assert await actions.reconcile(job) == []
    parcel.may_finish.set()
    assert (await running).status == ActionStatus.CONFIRMED


async def test_a_slow_worker_that_was_given_up_on_still_reports(
    services, actions, policy, parcel, job, approved
):
    parcel.may_finish = asyncio.Event()
    running = asyncio.create_task(actions.run(approved.id))
    await parcel.began.wait()
    [doubted] = await new_ledger(services, policy, parcel).reconcile(job)
    assert doubted.status == ActionStatus.UNKNOWN
    parcel.may_finish.set()
    assert (await running).status == ActionStatus.CONFIRMED


async def test_a_person_settles_what_nobody_knows(services, actions, parcel, job, ann, interrupted):
    await actions.reconcile(job)
    await set_job(services, job, status=JobStatus.WAITING, waiting_for="approval")
    result = await actions.resolve(interrupted.id, True, "Bob rang to say thanks.", ann)
    assert result.status == ActionStatus.CONFIRMED
    assert result.receipt == "Ann found that it happened. Bob rang to say thanks."
    async with services.database.session() as session:
        assert (await session.get_one(JobRow, job)).status == JobStatus.QUEUED
    assert await actions.resolve(interrupted.id, True, "", ann) == result  # a second click
    with pytest.raises(Conflict):
        await actions.resolve(interrupted.id, False, "", ann)


async def test_a_viewer_does_not_settle_it(services, actions, job, interrupted):
    await actions.reconcile(job)
    [owner, *_] = await services.people.everyone()
    viewer = await services.people.add(PersonWrite(name="Vic", role=Role.VIEWER), owner)
    async with services.database.session() as session:
        session.add(JobGrantRow(job_id=job, person_id=viewer.id))
    with pytest.raises(Forbidden):
        await actions.resolve(interrupted.id, False, "", viewer)


async def test_once_settled_as_not_happened_it_may_be_proposed_again(
    actions, job, ann, interrupted
):
    await actions.reconcile(job)
    await actions.resolve(interrupted.id, False, "", ann)
    again = await actions.propose(job, "parcel", ASK)
    assert (again.status, again.id != interrupted.id) == (ActionStatus.PROPOSED, True)
