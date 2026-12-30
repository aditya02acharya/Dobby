import asyncio

import pytest
from sqlalchemy import select

from dobby.actions.replies import reply
from dobby.contract import (
    Action,
    ActionDecision,
    ActionStatus,
    CommandKind,
    CommandTiming,
    JobStatus,
    Permission,
    Person,
    PersonWrite,
    Role,
    SourceKind,
    Verb,
)
from dobby.core.errors import Conflict, Forbidden, Invalid, NotFound
from dobby.store.tables import CommandRow, EventRow, JobGrantRow, JobRow, PersonRow, SourceRow
from tests.support.rows import MOMENT

from .conftest import new_ledger, permit, set_action, set_job

ASK = {"to": "bob@example.com", "content": "Dear Bob"}


def yes(action, guidance=""):
    return ActionDecision(approve=True, fingerprint=action.fingerprint, guidance=guidance)


def no(action, guidance=""):
    return ActionDecision(approve=False, fingerprint=action.fingerprint, guidance=guidance)


async def events_of(services, job_id):
    async with services.database.session() as session:
        rows = await session.scalars(
            select(EventRow).where(EventRow.job_id == job_id).order_by(EventRow.seq)
        )
        return [row.type for row in rows]


async def tell(services, job_id, kind=CommandKind.STEER):
    async with services.database.session() as session:
        session.add(
            CommandRow(
                job_id=job_id,
                number=1,
                kind=kind,
                timing=CommandTiming.NOW,
                by="Owner",
                at=services.clock.now(),
            )
        )


async def test_an_approved_action_is_carried_out_once_and_keeps_its_receipt(
    services, actions, parcel, job, ann
):
    action = await actions.propose(job, "parcel", ASK, reason="The brief asks for it")
    assert action.status == ActionStatus.PROPOSED
    assert parcel.sent == []

    await actions.decide(action.id, yes(action, "Thank you"), ann)
    first = await actions.run(action.id)
    again = await actions.run(action.id)

    assert first == again
    assert (first.status, first.receipt) == (ActionStatus.CONFIRMED, "Signed for by Ann")
    assert (first.decided_by, first.guidance) == ("Ann", "Thank you")
    assert parcel.sent == [(action.id, ASK)]
    assert await events_of(services, job) == [
        "action.proposed",
        "action.decided",
        "action.started",
        "action.finished",
    ]


async def test_nothing_runs_without_a_decision(actions, parcel, job):
    action = await actions.propose(job, "parcel", ASK)
    with pytest.raises(Conflict):
        await actions.run(action.id)
    assert parcel.sent == []


async def test_what_is_allowed_is_still_recorded(services, actions, parcel, job):
    await permit(services, share=Permission.ALLOW)
    action = await actions.propose(job, "parcel", ASK)
    assert (action.status, action.decided_by) == (ActionStatus.APPROVED, "your limits")
    assert await actions.ready(job) == [action.id]
    await actions.run(action.id)
    assert await actions.ready(job) == []
    assert len(parcel.sent) == 1
    assert "action.proposed" in await events_of(services, job)


async def test_what_is_denied_gives_the_agent_a_reason_and_asks_nobody(
    services, actions, parcel, job
):
    await permit(services, share=Permission.DENY)
    action = await actions.propose(job, "parcel", ASK)
    assert action.status == ActionStatus.DENIED
    said = reply(action)
    assert "The organisation does not permit this job to share." in said
    assert "nothing happened" in said
    assert (await actions.propose(job, "parcel", ASK)).id == action.id
    await permit(services, share=Permission.ASK)
    assert (await actions.propose(job, "parcel", ASK)).status == ActionStatus.PROPOSED


async def test_what_a_person_says_with_a_refusal_reaches_the_agent(actions, job, ann):
    action = await actions.propose(job, "parcel", ASK)
    action = await actions.decide(action.id, no(action, "Wait for the corrected total."), ann)
    assert "refused by Ann" in reply(action)
    assert "Ann says: Wait for the corrected total." in reply(action)


async def test_asking_again_neither_nags_nor_repeats(services, actions, parcel, job, ann, clock):
    action = await actions.propose(job, "parcel", ASK)
    assert (await actions.propose(job, "parcel", ASK)).id == action.id
    await actions.decide(action.id, no(action), ann)
    assert (await actions.propose(job, "parcel", ASK)).id == action.id

    clock.advance(60)
    await tell(services, job)  # a person says something new, so the answer may be different
    second = await actions.propose(job, "parcel", ASK)
    assert second.id != action.id
    await actions.decide(second.id, yes(second), ann)
    await actions.run(second.id)
    assert (await actions.propose(job, "parcel", ASK)).status == ActionStatus.CONFIRMED
    assert len(parcel.sent) == 1


async def test_identical_proposals_at_the_same_moment_become_one(actions, job):
    found = await asyncio.gather(*(actions.propose(job, "parcel", ASK) for _ in range(5)))
    assert len({action.id for action in found}) == 1


async def test_a_call_repeated_after_a_crash_finds_its_action(actions, job):
    first = await actions.propose(job, "parcel", ASK, action_id="act_1")
    again = await actions.propose(job, "parcel", ASK, action_id="act_1")
    assert first.id == again.id == "act_1"


# --- Approvals belong to exact content --------------------------------------------------------


async def test_a_new_version_voids_the_approval_and_shows_what_changed(actions, parcel, job, ann):
    first = await actions.propose(job, "parcel", ASK, terms="Net 30")
    await actions.decide(first.id, yes(first), ann)
    second = await actions.propose(
        job, "parcel", ASK | {"content": "Dear Robert"}, terms="Net 60", replaces_id=first.id
    )
    [old, new] = await actions.of_job(job)
    assert old.status == ActionStatus.VOIDED
    assert new == second
    assert (second.status, second.replaces_id) == (ActionStatus.PROPOSED, first.id)
    assert [(c.field, c.before, c.after) for c in second.changes] == [
        ("content", "Dear Bob", "Dear Robert"),
        ("terms", "Net 30", "Net 60"),
    ]
    assert (await actions.run(first.id)).status == ActionStatus.VOIDED
    assert parcel.sent == []


async def test_a_retry_after_a_refusal_is_shown_as_one(actions, job, ann):
    """The agent does not say that it is trying again. The person sees it anyway."""
    first = await actions.propose(job, "parcel", ASK)
    await actions.decide(first.id, no(first, "Say Robert"), ann)
    second = await actions.propose(job, "parcel", ASK | {"content": "Dear Robert"})
    assert second.replaces_id == first.id
    assert [change.field for change in second.changes] == ["content"]


async def test_only_an_open_action_of_this_job_can_be_replaced(actions, job, ann):
    done = await actions.propose(job, "parcel", ASK)
    await actions.decide(done.id, yes(done), ann)
    await actions.run(done.id)
    other = ASK | {"content": "Again"}
    with pytest.raises(Conflict):
        await actions.propose(job, "parcel", other, replaces_id=done.id)
    with pytest.raises(Invalid):
        await actions.propose(job, "parcel", other, replaces_id="act_of_another_job")


async def test_an_approval_for_another_version_does_not_count(actions, job, ann):
    action = await actions.propose(job, "parcel", ASK)
    with pytest.raises(Conflict) as refused:
        await actions.decide(action.id, ActionDecision(approve=True, fingerprint="0" * 64), ann)
    assert refused.value.detail == {"fingerprint": action.fingerprint}


async def test_a_decision_is_made_once(services, actions, job, ann):
    action = await actions.propose(job, "parcel", ASK)
    decided = await actions.decide(action.id, yes(action), ann)
    assert await actions.decide(action.id, yes(action), ann) == decided  # a second click
    [owner, *_] = await services.people.everyone()
    with pytest.raises(Conflict):
        await actions.decide(action.id, yes(action), owner)
    refused = await actions.decide(action.id, no(action), ann)  # withdraws the approval
    assert await actions.decide(action.id, no(action), ann) == refused
    for person in (ann, owner):
        with pytest.raises(Conflict, match="already refused"):
            await actions.decide(action.id, yes(action), person)


async def test_opposite_decisions_at_the_same_moment_have_one_winner(services, actions, job, ann):
    action = await actions.propose(job, "parcel", ASK)
    [owner, *_] = await services.people.everyone()
    results = await asyncio.gather(
        actions.decide(action.id, yes(action), ann),
        actions.decide(action.id, no(action), owner),
        return_exceptions=True,
    )
    # "No" after "yes" withdraws the approval, and "yes" after "no" is refused.
    approval, refusal = results
    assert isinstance(refusal, Action)
    assert refusal.status == ActionStatus.DENIED
    assert isinstance(approval, Conflict | Action)
    [last] = await actions.of_job(job)
    assert (last.status, last.decided_by) == (ActionStatus.DENIED, owner.name)


async def test_strangers_and_viewers_cannot_approve(services, actions, job, ann):
    [owner, *_] = await services.people.everyone()
    stranger = await services.people.add(PersonWrite(name="Eve", role=Role.APPROVER), owner)
    viewer = await services.people.add(PersonWrite(name="Vic", role=Role.MEMBER), owner)
    async with services.database.session() as session:
        session.add(JobGrantRow(job_id=job, person_id=viewer.id, can_approve=True))
    action = await actions.propose(job, "parcel", ASK)
    with pytest.raises(NotFound):
        await actions.decide(action.id, yes(action), stranger)
    with pytest.raises(Forbidden):
        await actions.decide(action.id, yes(action), viewer)


async def test_an_old_proposal_expires_and_the_job_goes_on(services, actions, job, ann, clock):
    action = await actions.propose(job, "parcel", ASK)
    await set_job(services, job, status=JobStatus.WAITING, waiting_for="approval")
    clock.advance(8 * 86_400)
    with pytest.raises(Conflict):
        await actions.decide(action.id, yes(action), ann)
    [kept] = await actions.of_job(job)
    assert kept.status == ActionStatus.EXPIRED
    async with services.database.session() as session:
        assert (await session.get_one(JobRow, job)).status == JobStatus.QUEUED


async def test_housekeeping_expires_what_nobody_decided(actions, job, clock):
    await actions.propose(job, "parcel", ASK)
    assert await actions.expire() == 0
    clock.advance(8 * 86_400)
    assert await actions.expire() == 1
    assert await actions.expire() == 0


async def test_a_decision_wakes_the_job_that_waits_for_it(services, actions, job, ann):
    action = await actions.propose(job, "parcel", ASK)
    await set_job(services, job, status=JobStatus.WAITING, waiting_for="approval")
    await actions.decide(action.id, yes(action), ann)
    async with services.database.session() as session:
        assert (await session.get_one(JobRow, job)).status == JobStatus.QUEUED


async def test_a_job_cannot_bury_people_in_requests(actions, job):
    for number in range(20):
        await actions.propose(job, "parcel", ASK | {"content": str(number)})
    with pytest.raises(Conflict):
        await actions.propose(job, "parcel", ASK | {"content": "one more"})


# --- Limits that change -----------------------------------------------------------------------


async def test_changed_limits_reach_open_actions(services, actions, parcel, job, ann):
    await permit(services, share=Permission.ALLOW)
    free = await actions.propose(job, "parcel", ASK)
    await permit(services, share=Permission.ASK)
    [asked] = await actions.reconsider(job)
    assert (asked.id, asked.status, asked.decided_by) == (free.id, ActionStatus.PROPOSED, None)
    assert asked.exposure == ["This was allowed without asking until the limits changed."]
    await actions.decide(asked.id, yes(asked), ann)
    assert await actions.reconsider(job) == []

    await set_job(services, job, limits={"permissions": {"share": "deny"}})
    [voided] = await actions.reconsider(job)
    assert voided.status == ActionStatus.VOIDED
    assert voided.receipt == "The limits of this job do not permit this job to share."
    assert (await actions.run(free.id)).status == ActionStatus.VOIDED
    assert parcel.sent == []


async def test_nothing_can_be_approved_once_it_is_not_permitted(services, actions, job, ann):
    action = await actions.propose(job, "parcel", ASK)
    await permit(services, share=Permission.DENY)
    with pytest.raises(Conflict):
        await actions.decide(action.id, yes(action), ann)
    [kept] = await actions.of_job(job)
    assert kept.status == ActionStatus.VOIDED


# --- The three bits ----------------------------------------------------------------------------


def a_source(job_id, number, **values):
    return SourceRow(
        job_id=job_id, number=number, retrieved_at=MOMENT, sha256="a", text_sha256="b", **values
    )


async def test_private_material_and_a_strangers_text_always_ask(services, actions, job):
    await permit(services, share=Permission.ALLOW)
    async with services.database.session() as session:
        session.add_all(
            [
                a_source(job, 1, kind=SourceKind.FILE, title="Salaries.xlsx", private=True),
                a_source(job, 2, kind=SourceKind.WEB, title="A blog post"),
            ]
        )
        (await session.get_one(JobRow, job)).read_private = True
    action = await actions.propose(job, "parcel", ASK)
    assert action.status == ActionStatus.PROPOSED
    [private, untrusted, together] = action.exposure
    assert "Salaries.xlsx" in private
    assert "A blog post" in untrusted
    assert "a person always decides" in together


@pytest.mark.parametrize("bit", ["read_private", "read_untrusted"])
async def test_two_of_the_three_do_not(services, actions, job, bit):
    await permit(services, share=Permission.ALLOW)
    await set_job(services, job, **{bit: True})
    action = await actions.propose(job, "parcel", ASK)
    assert action.status == ActionStatus.APPROVED
    assert len(action.exposure) == 1


async def test_the_card_follows_what_the_job_reads_until_somebody_decides(
    services, actions, job, ann
):
    action = await actions.propose(job, "parcel", ASK)
    assert action.exposure == []
    await set_job(services, job, read_private=True)
    [waiting] = await actions.of_job(job)
    assert waiting.exposure == ["This job has read private material."]
    await actions.decide(action.id, yes(action), ann)
    await set_job(services, job, read_untrusted=True)
    [decided] = await actions.of_job(job)
    assert decided.exposure == waiting.exposure


async def test_an_action_that_may_repeat_an_unknown_one_asks_and_says_so(
    services, actions, parcel, job
):
    await permit(services, share=Permission.ALLOW)
    parcel.error = RuntimeError("the line went dead")
    first = await actions.propose(job, "parcel", ASK)
    assert (await actions.run(first.id)).status == ActionStatus.UNKNOWN
    similar = await actions.propose(job, "parcel", ASK | {"content": "Dear Bob,"})
    assert similar.status == ActionStatus.PROPOSED
    assert any("nobody knows whether" in line for line in similar.exposure)
    assert (await actions.propose(job, "parcel", ASK)).id == first.id


async def test_an_ended_job_proposes_nothing(services, actions, job):
    await set_job(services, job, status=JobStatus.CANCELLED)
    with pytest.raises(Conflict):
        await actions.propose(job, "parcel", ASK)


async def test_what_waits_ends_with_the_job(services, actions, parcel, job, ann):
    action = await actions.propose(job, "parcel", ASK)
    await actions.decide(action.id, yes(action), ann)
    [closed] = await actions.void_open(job, "The job was cancelled.")
    assert (closed.status, closed.receipt) == (ActionStatus.VOIDED, "The job was cancelled.")
    assert (await actions.run(action.id)).status == ActionStatus.VOIDED
    assert parcel.sent == []


async def test_verbs_are_separate(services, actions, job):
    await permit(services, share=Permission.ALLOW)
    shared = await actions.propose(job, "parcel", ASK)
    published = await actions.propose(job, "parcel", ASK | {"verb": "publish"})
    assert (shared.status, published.status) == (ActionStatus.APPROVED, ActionStatus.PROPOSED)
    assert published.verb == Verb.PUBLISH


# --- Taking an approval back, damaged records, and decisions that race ---------------


async def test_an_approval_can_be_withdrawn_before_it_runs(services, actions, parcel, job, ann):
    action = await actions.propose(job, "parcel", ASK)
    await actions.decide(action.id, yes(action), ann)

    withdrawn = await actions.decide(action.id, no(action, "Not today after all"), ann)
    assert (withdrawn.status, withdrawn.decided_by) == (ActionStatus.DENIED, "Ann")
    assert withdrawn.guidance == "Not today after all"
    assert (await actions.run(action.id)).status == ActionStatus.DENIED
    assert parcel.sent == []
    assert await actions.ready(job) == []
    assert (await events_of(services, job))[-2:] == ["action.decided", "action.decided"]


async def test_what_the_limits_approved_can_be_withdrawn_by_a_person(
    services, actions, parcel, job, ann
):
    await permit(services, share=Permission.ALLOW)
    action = await actions.propose(job, "parcel", ASK)
    assert action.status == ActionStatus.APPROVED
    assert (await actions.decide(action.id, no(action), ann)).status == ActionStatus.DENIED
    await actions.run(action.id)
    assert parcel.sent == []


async def test_once_it_has_begun_an_approval_cannot_be_withdrawn(actions, parcel, job, ann):
    parcel.may_finish = asyncio.Event()
    action = await actions.propose(job, "parcel", ASK)
    await actions.decide(action.id, yes(action), ann)
    running = asyncio.create_task(actions.run(action.id))
    await parcel.began.wait()
    with pytest.raises(Conflict, match="It is executing"):
        await actions.decide(action.id, no(action), ann)
    parcel.may_finish.set()
    assert (await running).status == ActionStatus.CONFIRMED


async def test_whoever_asks_while_it_is_being_carried_out_waits_for_it(actions, parcel, job, ann):
    parcel.may_finish = asyncio.Event()
    action = await actions.propose(job, "parcel", ASK)
    await actions.decide(action.id, yes(action), ann)
    first = asyncio.create_task(actions.run(action.id))
    await parcel.began.wait()
    second = asyncio.create_task(actions.run(action.id))
    await asyncio.sleep(0.2)
    assert not second.done()  # it used to return "executing" at once
    parcel.may_finish.set()
    assert {(await first).status, (await second).status} == {ActionStatus.CONFIRMED}
    assert len(parcel.sent) == 1


@pytest.mark.parametrize(
    "damaged",
    [b"\xff\xfe not text", b"{half", b"[]", b'"text"', b'{"tool": "parcel"}', b""],
)
async def test_damaged_stored_bytes_end_as_voided(services, actions, parcel, job, ann, damaged):
    action = await actions.propose(job, "parcel", ASK)
    await actions.decide(action.id, yes(action), ann)
    await set_action(services, action.id, canonical=damaged)

    ended = await actions.run(action.id)
    assert ended.status == ActionStatus.VOIDED
    assert "no longer matches what was fingerprinted" in ended.receipt
    assert parcel.sent == []
    # The damaged record does not stand in the way of anything else in the job.
    assert [each.status for each in await actions.of_job(job)] == [ActionStatus.VOIDED]
    again = await actions.propose(job, "parcel", ASK)
    assert again.status == ActionStatus.PROPOSED
    assert again.replaces_id == action.id
    assert again.changes == []


async def test_a_decision_that_races_with_the_end_of_the_job_never_leaves_it_approved(
    services, policy, parcel, job, ann
):
    for _ in range(8):
        one, other = new_ledger(services, policy, parcel), new_ledger(services, policy, parcel)
        action = await one.propose(job, "parcel", ASK | {"content": f"Round {_}"})
        results = await asyncio.gather(
            one.decide(action.id, yes(action), ann),
            other.void_open(job, "The job was cancelled."),
            one.run(action.id),
            return_exceptions=True,
        )
        assert all(isinstance(r, Conflict) or not isinstance(r, Exception) for r in results)
        [*_, last] = await one.of_job(job)
        # Either it ran before the job ended, or it never will.
        assert last.status in {ActionStatus.VOIDED, ActionStatus.CONFIRMED}
        assert len(parcel.sent) == (1 if last.status == ActionStatus.CONFIRMED else 0)
        parcel.sent.clear()


async def test_a_decision_that_races_with_narrower_limits_is_not_carried_out_against_them(
    services, policy, parcel, job, ann
):
    for round_ in range(6):
        await permit(services, share=Permission.ASK)
        one, other = new_ledger(services, policy, parcel), new_ledger(services, policy, parcel)
        action = await one.propose(job, "parcel", ASK | {"content": f"Round {round_}"})

        async def forbid(ledger=other):
            await permit(services, share=Permission.DENY)
            return await ledger.reconsider(job)

        results = await asyncio.gather(
            one.decide(action.id, yes(action), ann), forbid(), return_exceptions=True
        )
        assert all(isinstance(r, Conflict) or not isinstance(r, Exception) for r in results)
        ended = await one.run(action.id) if results[0] is not None else None
        [*_, last] = await one.of_job(job)
        assert last.status == ActionStatus.VOIDED, (round_, results, ended)
        assert parcel.sent == []


async def test_two_people_deciding_at_once_leave_one_decision(services, policy, parcel, job, ann):
    async with services.database.session() as session:
        bob = PersonRow(id="bob", name="Bob", role=Role.APPROVER, created_at=MOMENT)
        session.add_all([bob, JobGrantRow(job_id=job, person_id="bob", can_approve=True)])
    other_person = Person.model_validate(bob)
    for round_ in range(6):
        ledger = new_ledger(services, policy, parcel)
        action = await ledger.propose(job, "parcel", ASK | {"content": f"Round {round_}"})
        results = await asyncio.gather(
            ledger.decide(action.id, yes(action), ann),
            ledger.decide(action.id, no(action), other_person),
            return_exceptions=True,
        )
        [*_, last] = await ledger.of_job(job)
        # A refusal after an approval withdraws it, so "no" wins whenever both were recorded.
        refused = not isinstance(results[1], Exception)
        assert last.status == (ActionStatus.DENIED if refused else ActionStatus.APPROVED)
        assert (await ledger.run(action.id)).status in {ActionStatus.DENIED, ActionStatus.CONFIRMED}
        assert len(parcel.sent) == (0 if refused else 1)
        parcel.sent.clear()
