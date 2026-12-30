import asyncio
import math
from ipaddress import ip_address
from typing import override

import httpx2
import pytest
from sqlalchemy import select
from starlette.responses import RedirectResponse, Response

from dobby.actions.executors import Executors
from dobby.actions.ledger import Actions
from dobby.actions.web_request import WebRequestExecutor
from dobby.contract import ActionDecision, ActionStatus, Permission, Verb
from dobby.core.crypto import KeyRing, SecretBox
from dobby.core.errors import Invalid
from dobby.sources.addresses import PrivateHosts
from dobby.sources.transport import GuardedTransport
from dobby.store.tables import ActionRow, EventRow, JobRow
from tests.support.web import in_pieces, running_site

from .conftest import permit


class ToSite(httpx2.AsyncBaseTransport):
    """`api.example.com` is the site of the test. Keeps the last request as it was sent."""

    def __init__(self, port):
        self.port = port
        self.inner = httpx2.AsyncHTTPTransport()

    @override
    async def handle_async_request(self, request):
        assert request.url.host == "api.example.com"
        request.url = request.url.copy_with(scheme="http", host="127.0.0.1", port=self.port)
        return await self.inner.handle_async_request(request)

    @override
    async def aclose(self):
        await self.inner.aclose()


@pytest.fixture
def site():
    with running_site() as site:
        yield site


def ledger(services, policy, transport):
    executor = WebRequestExecutor(transport, services.secrets, services.settings)
    return Actions(
        services.database, services.events, services.clock, policy, Executors.of([executor])
    )


@pytest.fixture
def actions(services, policy, site):
    return ledger(services, policy, lambda: ToSite(site.port))


def a_request(**changes):
    return {"method": "POST", "url": "https://api.example.com/orders"} | changes


async def carried_out(actions, job, ann, request):
    action = await actions.propose(job, "web_request", request)
    decision = ActionDecision(approve=True, fingerprint=action.fingerprint)
    await actions.decide(action.id, decision, ann)
    return await actions.run(action.id)


async def test_the_bytes_that_were_shown_are_sent(actions, site, job, ann):
    site.pages["/orders"] = Response('{"order": 7}', 201)
    action = await actions.propose(
        job, "web_request", a_request(body={"item": "Grüße", "count": 2, "a": [1.50]})
    )
    shown = '{\n  "item": "Grüße",\n  "count": 2,\n  "a": [\n    1.5\n  ]\n}'
    assert action.preview == (
        f"POST https://api.example.com/orders\nContent-Type: application/json\n\n{shown}"
    )
    assert (action.verb, action.reversible) == (Verb.SHARE, False)
    decision = ActionDecision(approve=True, fingerprint=action.fingerprint)
    await actions.decide(action.id, decision, ann)
    result = await actions.run(action.id)
    assert result.status == ActionStatus.CONFIRMED
    assert result.receipt == 'api.example.com answered HTTP 201: {"order": 7}'
    [sent] = site.requests
    assert sent.headers["idempotency-key"] == action.id
    assert sent.headers["content-length"] == str(len(shown.encode()))


async def test_a_credential_is_used_and_never_shown(services, actions, site, job, ann):
    site.pages["/orders"] = Response("ok")
    secret = "sk-live-0123456789abcdef"
    result = await carried_out(
        actions,
        job,
        ann,
        a_request(
            headers={"Authorization": f"Bearer {secret}", "X-Api-Key": "short", "X-Team": "a"}
        ),
    )
    assert site.requests[0].headers["authorization"] == f"Bearer {secret}"
    assert site.requests[0].headers["x-api-key"] == "short"
    seen = result.model_dump_json()
    assert secret not in seen
    assert "short" not in seen
    assert "Authorization: (hidden, ends in cdef)" in result.preview
    assert "X-Team: a" in result.preview
    async with services.database.session() as session:
        row = await session.get_one(ActionRow, result.id)
        assert secret.encode() not in row.canonical
        events = await session.scalars(select(EventRow).where(EventRow.job_id == job))
        assert all(secret not in str(event.data) for event in events)
        # Whoever signs in is told what others are not.
        assert (await session.get_one(JobRow, job)).read_private


async def test_a_credential_that_no_longer_opens_sends_nothing(
    services, policy, actions, site, job, ann, tmp_path
):
    action = await actions.propose(job, "web_request", a_request(headers={"X-Api-Key": "k"}))
    decision = ActionDecision(approve=True, fingerprint=action.fingerprint)
    await actions.decide(action.id, decision, ann)
    other_key = SecretBox(KeyRing(tmp_path / "other.json"))
    executor = WebRequestExecutor(lambda: ToSite(site.port), other_key, services.settings)
    restarted = Actions(
        services.database, services.events, services.clock, policy, Executors.of([executor])
    )
    result = await restarted.run(action.id)
    assert result.status == ActionStatus.FAILED
    assert result.receipt.startswith("Nothing was sent.")
    assert site.requests == []


async def test_headers_that_were_once_a_mark_for_credentials(actions, job):
    action = await actions.propose(
        job, "web_request", a_request(headers={"sealed": "one", "hint": "two"})
    )
    assert "sealed: one\nhint: two" in action.preview


async def test_an_answer_that_never_ends_still_counts(actions, site, job, ann, monkeypatch):
    monkeypatch.setattr("dobby.actions.web_request._READING_SECONDS", 0.5)

    async def drip():
        while True:
            yield b"."
            await asyncio.sleep(0.05)

    site.pages["/orders"] = in_pieces(drip, {})
    async with asyncio.timeout(10):
        result = await carried_out(actions, job, ann, a_request())
    assert result.status == ActionStatus.CONFIRMED
    assert result.receipt.startswith("api.example.com answered HTTP 200: ...")


async def test_the_same_request_with_a_credential_is_still_the_same(actions, job):
    request = a_request(headers={"Authorization": "Bearer 0123456789abcdef"})
    first = await actions.propose(job, "web_request", request)
    assert (await actions.propose(job, "web_request", request)).id == first.id


@pytest.mark.parametrize(
    ("answer", "status"),
    [
        (Response("", 204), ActionStatus.CONFIRMED),
        (Response("no such order", 404), ActionStatus.FAILED),
        (Response("slow down", 429), ActionStatus.FAILED),
        (Response("oops", 502), ActionStatus.UNKNOWN),
        (Response("", 408), ActionStatus.UNKNOWN),
        (RedirectResponse("https://elsewhere.example/", 303), ActionStatus.UNKNOWN),
        (RedirectResponse("https://elsewhere.example/", 307), ActionStatus.FAILED),
    ],
)
async def test_what_an_answer_means(actions, site, job, ann, answer, status):
    site.pages["/orders"] = answer
    assert (await carried_out(actions, job, ann, a_request())).status == status
    assert len(site.requests) == 1  # neither repeated nor followed elsewhere


async def test_an_answer_is_shown_in_part_and_without_tricks(actions, site, job, ann):
    site.pages["/orders"] = Response("\u202eevil" + "x" * 3_000_000)
    result = await carried_out(actions, job, ann, a_request())
    assert "[U+202E]evil" in result.receipt
    assert len(result.receipt) < 1_000


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (httpx2.ConnectError("no route"), ActionStatus.FAILED),
        (httpx2.ProxyError("403 Forbidden"), ActionStatus.FAILED),
        (httpx2.ReadTimeout("silence"), ActionStatus.UNKNOWN),
        (httpx2.RemoteProtocolError("closed"), ActionStatus.UNKNOWN),
    ],
)
async def test_how_a_connection_can_break(services, policy, job, ann, error, status):
    def broken(_):
        raise error

    actions = ledger(services, policy, lambda: httpx2.MockTransport(broken))
    assert (await carried_out(actions, job, ann, a_request())).status == status


async def test_a_name_that_leads_inside_is_not_contacted(services, policy, site, job, ann):
    """The name looks public, and only DNS shows where it leads."""

    async def resolver(host, port):
        return [ip_address("127.0.0.1")]

    actions = ledger(
        services, policy, lambda: GuardedTransport(PrivateHosts(frozenset()), resolver=resolver)
    )
    url = f"http://api.example.com:{site.port}/orders"
    result = await carried_out(actions, job, ann, a_request(url=url))
    assert result.status == ActionStatus.FAILED
    assert "Nothing was sent. api.example.com is inside a private network" in result.receipt
    assert site.requests == []


@pytest.mark.parametrize(
    "request_",
    [
        a_request(url="http://localhost/x"),
        a_request(url="http://169.254.169.254/latest"),
        a_request(url="http://2130706433/"),
        a_request(url="http://postgres:5432/"),
        a_request(url="https://api.example.com:25/"),
        a_request(url="https://user:pass@api.example.com/"),
        a_request(url="ftp://api.example.com/"),
        a_request(url="https://api.example.com/a b"),
        a_request(method="GET"),
        a_request(method="CONNECT"),
        a_request(headers={"X-A": "b\r\nX-B: c"}),
        a_request(headers={"X-A\r\nX-B": "c"}),
        a_request(headers={"Host": "other.example"}),
        a_request(headers={"content-length": "0"}),
        a_request(headers={"Transfer-Encoding": "chunked"}),
        a_request(body="x" * 500_001),
        a_request(check_url="https://other.example/", check_text="x"),
        a_request(check_url="https://api.example.com/"),
        a_request(check_text="x"),
        a_request(headers={"X-Team": " a"}),
        a_request(body={"amount": math.nan}),
    ],
)
async def test_what_is_refused_before_anyone_is_asked(actions, job, request_):
    with pytest.raises(Invalid):
        await actions.propose(job, "web_request", request_)


async def test_the_method_and_not_the_agent_sets_the_least_authority(services, actions, job):
    await permit(services, change=Permission.DENY, share=Permission.ALLOW)
    inspect = await actions.propose(job, "web_request", a_request(method="DELETE", verb="inspect"))
    assert (inspect.verb, inspect.status) == (Verb.CHANGE, ActionStatus.DENIED)
    publish = await actions.propose(job, "web_request", a_request(verb="publish"))
    assert (publish.verb, publish.status) == (Verb.PUBLISH, ActionStatus.PROPOSED)


async def test_a_raw_request_is_never_carried_out_without_a_person(services, actions, site, job):
    """Only the agent says what it does at the other end."""
    await permit(
        services, **dict.fromkeys(("share", "change", "publish", "spend"), Permission.ALLOW)
    )
    for more in ({}, {"verb": "publish"}, {"method": "DELETE"}):
        action = await actions.propose(job, "web_request", a_request(**more))
        assert action.status == ActionStatus.PROPOSED
    assert site.requests == []


@pytest.mark.parametrize(
    ("forbidden", "request_"),
    [
        ("share", {}),
        ("share", {"verb": "spend"}),
        ("share", {"method": "PUT"}),
        ("change", {"method": "PATCH"}),
        ("spend", {"verb": "spend"}),
    ],
)
async def test_every_kind_a_raw_request_may_be_has_to_be_permitted(
    services, actions, job, forbidden, request_
):
    await permit(services, **{forbidden: Permission.DENY})
    action = await actions.propose(job, "web_request", a_request(**request_))
    assert action.status == ActionStatus.DENIED
    assert action.guidance == f"The organisation does not permit this job to {forbidden}."


async def test_a_raw_request_is_withdrawn_when_sharing_is_forbidden(services, actions, job, ann):
    action = await actions.propose(job, "web_request", a_request(verb="spend"))
    decision = ActionDecision(approve=True, fingerprint=action.fingerprint)
    await actions.decide(action.id, decision, ann)
    await permit(services, share=Permission.DENY)
    assert (await actions.run(action.id)).status == ActionStatus.VOIDED


async def test_an_address_in_other_letters(actions, job):
    action = await actions.propose(
        job, "web_request", a_request(url="http://ap\u0456.EXAMPLE.com/x#part")
    )
    assert action.destination == "http://xn--ap-ioc.example.com/x"
    assert "Cyrillic and Latin" in action.destination_note
    assert "not encrypted" in action.destination_note


# --- Looking whether it happened ---------------------------------------------------------------

CHECKED = {"check_url": "https://api.example.com/list", "check_text": "Order 7"}


async def test_what_is_there_already_is_not_done_again(actions, site, job, ann):
    site.pages["/list"] = Response("Order 7")
    result = await carried_out(actions, job, ann, a_request(**CHECKED))
    assert result.status == ActionStatus.FAILED
    assert "Nothing was sent, because" in result.receipt
    assert site.paths() == ["/list"]


async def test_a_doubtful_answer_is_settled_by_looking(actions, site, job, ann):
    def order(_):
        site.pages["/list"] = Response("Order 7")
        return Response("bad gateway", 502)

    site.pages["/orders"] = order
    result = await carried_out(actions, job, ann, a_request(**CHECKED))
    assert result.status == ActionStatus.CONFIRMED
    assert "It happened" in result.receipt
    assert site.paths() == ["/list", "/orders", "/list"]


async def test_not_seeing_it_proves_nothing(actions, site, job, ann):
    site.pages["/orders"] = Response("bad gateway", 502)
    result = await carried_out(actions, job, ann, a_request(**CHECKED))
    assert result.status == ActionStatus.UNKNOWN
    assert "does not show the expected text" in result.receipt
    [again] = await actions.reconcile(job)
    assert again.receipt == result.receipt
    assert site.paths().count("/orders") == 1
