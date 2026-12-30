import pytest

from dobby.actions.mail import Mailer
from dobby.actions.tools import ProposeEmail, ProposeRequest
from dobby.actions.web_request import WebRequestExecutor
from dobby.contract import Permission, StrandRole, Verb
from dobby.store.tables import StrandRow
from dobby.tools.base import ToolContext
from tests.support.rows import MOMENT


@pytest.fixture
async def ctx(services, job):
    async with services.database.session() as session:
        strand = StrandRow(
            job_id=job, role=StrandRole.LEAD, title="Lead", model="g/m", created_at=MOMENT
        )
        session.add(strand)
    limits = await services.policy.effective(job)
    return ToolContext(job, strand.id, StrandRole.LEAD, limits, call_id="call_7")


def denied(ctx, *verbs):
    permissions = ctx.limits.permissions | dict.fromkeys(verbs, Permission.DENY)
    limits = ctx.limits.model_copy(update={"permissions": permissions})
    return ToolContext(ctx.job_id, ctx.strand_id, ctx.role, limits)


async def test_a_request_waits_for_a_person(services, ctx, job):
    tool = ProposeRequest(services.actions)
    args = tool.schema.model_validate(
        {
            "method": "POST",
            "url": "https://api.example.com/orders",
            "body": {"item": 7},
            "terms": "40 euros",
            "reason": "The brief asks for the order.",
        }
    )
    result = await tool(ctx, args)
    assert result.text.startswith("proposed: POST request to api.example.com (act_7) waits")
    assert not result.failed
    [action] = await services.actions.of_job(job)
    assert (action.id, action.tool) == ("act_7", WebRequestExecutor.tool)
    assert (action.terms, action.reason) == ("40 euros", "The brief asks for the order.")


def test_who_is_offered_which(services, ctx, settings):
    mail = settings.model_copy(update={"smtp_host": "mail.example", "smtp_from": "d@own.example"})
    email, request = ProposeEmail(services.actions, Mailer(mail)), ProposeRequest(services.actions)
    assert email.available(ctx)
    assert request.available(ctx)
    assert not ProposeEmail(services.actions, Mailer(settings)).available(ctx)  # it could only fail
    assert not email.available(denied(ctx, Verb.SHARE))
    assert request.available(denied(ctx, Verb.SHARE))
    everything = denied(ctx, Verb.SHARE, Verb.CHANGE, Verb.PUBLISH, Verb.SPEND)
    assert not request.available(everything)
    assistant = ToolContext(ctx.job_id, ctx.strand_id, StrandRole.ASSISTANT, ctx.limits)
    assert not email.available(assistant)
    assert not request.available(assistant)


def test_the_arguments_are_strict_and_a_missing_reason_is_no_mistake():
    for tool in (ProposeEmail, ProposeRequest):
        schema = tool.schema.model_json_schema()
        assert schema["additionalProperties"] is False
        assert "reason" not in schema["required"]
