"""What has happened once is not proposed again as if it were new, in whatever way it comes up."""

import pytest

from dobby.actions.tools import ProposeRequest
from dobby.contract import ActionStatus, Permission, StrandRole
from dobby.store.tables import ActionRow, StrandRow
from dobby.tools.base import ToolContext
from dobby.tools.proposing import propose
from tests.support.rows import MOMENT

from .conftest import permit, set_action
from .test_ledger import ASK, no, tell, yes


async def carry_out(actions, action, ann):
    await actions.decide(action.id, yes(action), ann)
    return await actions.run(action.id)


@pytest.fixture
async def sent(services, actions, job, ann):
    """Sent on 30 December at 09:00, and an hour later somebody says something."""
    settings = await services.preferences.get()
    settings.timezone = "Europe/Berlin"
    await services.preferences.put(settings, "Owner")
    done = await carry_out(actions, await actions.propose(job, "parcel", ASK), ann)
    assert done.status == ActionStatus.CONFIRMED
    services.clock.advance(3600)
    await tell(services, job)
    return done


@pytest.fixture
async def ctx(services, job):
    async with services.database.session() as session:
        strand = StrandRow(
            job_id=job, role=StrandRole.LEAD, title="Lead", model="g/m", created_at=MOMENT
        )
        session.add(strand)
    limits = await services.policy.effective(job)
    return ToolContext(job, strand.id, StrandRole.LEAD, limits, call_id="call_8")


async def test_a_word_about_something_else_is_no_reason_to_repeat(actions, parcel, job, sent):
    again = await actions.propose(job, "parcel", ASK, once_more=False)
    assert (again.id, again.status) == (sent.id, ActionStatus.CONFIRMED)
    assert len(parcel.sent) == 1


async def test_other_terms_or_a_newer_dobby_do_not_make_it_new(actions, parcel, job, sent):
    """The agent words the terms anew, and an upgrade may change what a tool is."""
    parcel.definition = "v2"
    again = await actions.propose(job, "parcel", ASK, terms="No price.", once_more=False)
    assert again.id == sent.id


async def test_the_agent_hears_that_it_was_done_and_how_to_mean_it(actions, ctx, sent):
    told = await propose(actions, ctx, "parcel", ASK, once_more=False)
    assert told.text.startswith("confirmed: ")
    assert "this job has done the same before" in told.text
    assert "once_more" in told.text
    told = await propose(actions, ctx, "parcel", ASK | {"to": "eve@example.com"}, once_more=False)
    assert "before" not in told.text


async def test_a_repeat_that_is_meant_says_so_and_always_asks(
    services, actions, parcel, job, ann, sent
):
    await permit(services, share=Permission.ALLOW)
    again = await actions.propose(job, "parcel", ASK, once_more=True)
    assert again.status == ActionStatus.PROPOSED
    assert again.title == "Parcel to bob@example.com, once more"
    [first, *_] = again.exposure
    local = f"{MOMENT:%-d %B}, {MOMENT.hour + 1:02}:{MOMENT:%M}"
    assert first == f"Exactly this was already done on {local}. This would do it once more."
    assert (await actions.propose(job, "parcel", ASK, once_more=True)).id == again.id
    assert (await carry_out(actions, again, ann)).status == ActionStatus.CONFIRMED
    assert len(parcel.sent) == 2
    third = await actions.propose(job, "parcel", ASK, once_more=True)
    assert third.exposure[0] == first, "it says when the first one went out"


async def test_a_refused_repeat_is_not_asked_for_again(actions, job, ann, sent):
    again = await actions.propose(job, "parcel", ASK, once_more=True)
    await actions.decide(again.id, no(again), ann)
    assert (await actions.propose(job, "parcel", ASK, once_more=True)).id == again.id


async def test_a_tool_that_cannot_say_it_needs_a_new_word(services, actions, job, ann, sent):
    """Of another system, for example, whose arguments are not ours."""
    await permit(services, share=Permission.ALLOW)
    again = await actions.propose(job, "parcel", ASK)
    assert (again.status, again.title) == (
        ActionStatus.PROPOSED,
        "Parcel to bob@example.com, once more",
    )
    await carry_out(actions, again, ann)
    assert (await actions.propose(job, "parcel", ASK)).id == again.id


async def test_nearly_the_same_names_what_went_there_and_when(actions, job, sent):
    other = ASK | {"to": "eve@example.com, bob@example.com", "content": "Dear Bob,"}
    action = await actions.propose(job, "parcel", other, once_more=False)
    assert (action.status, action.title) == (ActionStatus.PROPOSED, f"Parcel to {other['to']}")
    said = f"This job has already sent something to bob@example.com on {MOMENT:%-d %B}, "
    assert action.exposure[0].startswith(said)
    assert action.exposure[0].endswith(": Parcel to bob@example.com.")
    assert not any("carried out" in line for line in action.exposure), "it is said once"


async def test_what_went_elsewhere_is_only_counted(actions, job, sent):
    action = await actions.propose(job, "parcel", ASK | {"to": "eve@example.com"})
    said = [line for line in action.exposure if "bob@example.com" in line]
    assert said == ["This job has already carried out one action outside, last to bob@example.com."]


async def test_two_open_proposals_of_one_effect_cannot_both_go_out(actions, parcel, job, ann):
    first = await actions.propose(job, "parcel", ASK, terms="Net 30")
    await actions.decide(first.id, yes(first), ann)
    second = await actions.propose(job, "parcel", ASK, terms="Payment within 30 days")
    assert second.replaces_id == first.id
    assert (await actions.run(first.id)).status == ActionStatus.VOIDED
    await carry_out(actions, second, ann)
    assert len(parcel.sent) == 1


async def test_what_may_have_happened_is_not_repeated_under_other_terms(actions, parcel, job, ann):
    parcel.error = RuntimeError("the line went dead")
    first = await carry_out(actions, await actions.propose(job, "parcel", ASK), ann)
    assert first.status == ActionStatus.UNKNOWN
    again = await actions.propose(job, "parcel", ASK, terms="None", once_more=True)
    assert again.id == first.id


async def test_a_refusal_by_the_limits_does_not_hide_what_was_done(services, actions, job, sent):
    await permit(services, share=Permission.DENY)
    refused = await actions.propose(job, "parcel", ASK, once_more=True)
    assert refused.status == ActionStatus.DENIED
    await permit(services, share=Permission.ASK)
    assert (await actions.propose(job, "parcel", ASK, once_more=False)).id == sent.id


async def test_a_proposal_from_before_says_it_too(services, actions, job, ann):
    """Two that were open side by side, as an earlier version allowed."""
    first = await actions.propose(job, "parcel", ASK)
    other = await actions.propose(job, "parcel", ASK | {"content": "Dear Robert"})
    async with services.database.session() as session:
        same = (await session.get_one(ActionRow, first.id)).canonical
    await set_action(services, other.id, canonical=same)
    await carry_out(actions, first, ann)
    [_, left] = await actions.of_job(job)
    assert left.exposure[0].startswith("Exactly this was already done on ")


def test_the_model_can_say_that_it_means_it(services):
    fields = ProposeRequest(services.actions).schema.model_json_schema()["properties"]
    assert fields["once_more"]["default"] is False


# --- what counts as the same ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("first", "then"),
    [
        ({"to": "a@x.example, b@x.example"}, {"to": "B@x.example, a@x.example"}),
        ({"to": "a@x.example, b@x.example"}, {"to": "b@x.example"}),
        ({"content": "Chào Lê\u0301"}, {"content": "Chào L\u1ebf\n"}),
        ({"content": '{"id": 7, "on": true}'}, {"content": '{\n  "on": true, "id": 7\n}'}),
    ],
)
async def test_what_a_model_writes_differently_is_the_same(
    services, actions, parcel, job, ann, first, then
):
    await permit(services, share=Permission.ALLOW)
    done = await actions.run((await actions.propose(job, "parcel", ASK | first)).id)
    again = await actions.propose(job, "parcel", ASK | then, once_more=False)
    assert (again.id, len(parcel.sent)) == (done.id, 1)


@pytest.mark.parametrize(
    ("first", "then"),
    [
        ('{"on": true}', '{"on": 1}'),
        ("if a:\n    b()\nc()", "if a:\n    b()\n    c()"),
        ("Dear Bob", "Dear Bob, thank you"),
        ("[" * 100_000, "[" * 99_999),
    ],
)
async def test_what_says_something_else_is_new(actions, job, ann, first, then):
    await carry_out(actions, await actions.propose(job, "parcel", ASK | {"content": first}), ann)
    again = await actions.propose(job, "parcel", ASK | {"content": then}, once_more=False)
    assert again.status == ActionStatus.PROPOSED
    assert "once more" not in again.title


async def test_one_more_receiver_does_not_send_it_twice_to_the_others_unasked(
    services, actions, parcel, job, sent
):
    """A person says "send it to Eve too", and the agent adds her to the others."""
    await permit(services, share=Permission.ALLOW)
    wider = ASK | {"to": f"{ASK['to']}, eve@example.com"}
    action = await actions.propose(job, "parcel", wider, once_more=False)
    assert action.status == ActionStatus.PROPOSED
    assert action.exposure[0].startswith(
        "This job has already sent exactly this to bob@example.com on "
    )
    only = await actions.propose(job, "parcel", ASK | {"to": "eve@example.com"}, once_more=False)
    assert only.status == ActionStatus.APPROVED


async def test_two_approved_side_by_side_do_not_both_go_out(services, actions, parcel, job, ann):
    """As an earlier version allowed, or when the agent says that it replaces something else."""
    first = await actions.propose(job, "parcel", ASK)
    other = await actions.propose(job, "parcel", ASK | {"to": "eve@example.com"})
    second = await actions.propose(job, "parcel", ASK, terms="Net 30", replaces_id=other.id)
    for each in (first, second):
        await actions.decide(each.id, yes(each), ann)
    services.clock.advance(1)
    assert (await actions.run(first.id)).status == ActionStatus.CONFIRMED
    held = await actions.run(second.id)
    assert held.status == ActionStatus.PROPOSED
    assert held.exposure[0] == "The same was done after this was approved."
    assert held.exposure[1].startswith("Exactly this was already done on ")
    assert len(parcel.sent) == 1
    services.clock.advance(1)
    assert (await carry_out(actions, held, ann)).status == ActionStatus.CONFIRMED


async def test_what_may_have_reached_one_of_them_is_said(actions, parcel, job, ann):
    parcel.error = RuntimeError("the line went dead")
    await carry_out(actions, await actions.propose(job, "parcel", ASK), ann)
    both = ASK | {"to": "eve@example.com, bob@example.com"}
    action = await actions.propose(job, "parcel", both, once_more=False)
    assert any("nobody knows whether" in line for line in action.exposure)
