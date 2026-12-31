"""Tokens that end: fetched once for all, renewed in time, and explained when they are refused."""

import asyncio
import base64
import json
import logging
import re
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import httpx2
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.asymmetric.padding import MGF1, PSS
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.x509.oid import NameOID
from mock_gateway.providers.company import SUBSCRIPTION, Company
from mock_gateway.providers.tokens import (
    AUDIENCE,
    CLIENT,
    ENDED_SECRET,
    SECRET,
    TENANT,
    TokenServer,
)
from sqlalchemy import text

from dobby.contract import Gateway, GatewaySignInWrite, GatewayWrite, SignInMethod
from dobby.core.answers import limited
from dobby.core.errors import DobbyError, Invalid
from dobby.gateway.errors import KeyRejected, ModelNotAllowed, ModelUnavailable
from dobby.gateway.sign_in.jwt import encoded
from dobby.services import Services, build_services
from tests.support.clock import FakeClock

from .conftest import MakeCall
from .imitations import ENTRA, add, logins_at, priced, serving, work

MODEL = "company/gpt"


@pytest.fixture
def server(clock: FakeClock) -> TokenServer:
    return TokenServer(now=clock.monotonic, lifetime=3_660)


@pytest.fixture
async def company(services: Services, server: TokenServer) -> AsyncIterator[tuple[Company, str]]:
    imitation = Company(server)
    with serving(imitation.app()) as url:
        async with logins_at(services, server):
            yield imitation, f"{url}/v1"


@pytest.fixture
async def ref(services: Services, company: tuple[Company, str]) -> str:
    gateway = await add(services, "Company", company[1], "custom", sign_in=ENTRA)
    assert gateway.status == "ok", gateway.status_detail
    return await priced(services, gateway, MODEL)


async def ask(services: Services, make_call: MakeCall, ref: str) -> str:
    return (await services.model_client.complete(make_call("", model_ref=ref))).text


async def test_the_test_tells_each_step(services: Services, company: tuple[Company, str]) -> None:
    gateway = await add(services, "Company", company[1], "custom", sign_in=ENTRA)
    assert gateway.tested == (
        "Entra gave a token, valid for 61 minutes. The gateway accepted it. 1 model found."
    )
    sign_in = gateway.sign_in
    assert (sign_in.method, sign_in.tenant_id, sign_in.client_id) == ("entra", TENANT, CLIENT)
    assert sign_in.scope == f"{AUDIENCE}/.default", "which was entered without its end"
    assert (sign_in.renews, sign_in.renewal_works, sign_in.valid_minutes) == (True, True, 61)
    assert SECRET not in gateway.model_dump_json()


async def test_a_job_runs_over_several_lives_of_a_token(
    services: Services, server: TokenServer, ref: str, make_call: MakeCall, clock: FakeClock,
    company: tuple[Company, str],
) -> None:  # fmt: skip
    server.lifetime = 600
    server.withdraw_all()
    await ask(services, make_call, ref)
    asked = server.asked
    for _ in range(30):  # minutes
        answers = await asyncio.gather(*(ask(services, make_call, ref) for _ in range(8)))
        assert all(answers)
        clock.advance(60)
    assert 3 <= server.asked - asked <= 5, "one for each eight or nine minutes"
    assert company[0].refused == 1, "and only the one that was withdrawn was ever turned away"


async def test_many_at_once_ask_for_one_token(
    services: Services, server: TokenServer, ref: str, make_call: MakeCall, clock: FakeClock
) -> None:
    clock.advance(4_000)
    server.slow = 0.2
    before = server.asked
    await asyncio.gather(*(ask(services, make_call, ref) for _ in range(20)))
    assert server.asked == before + 1


async def test_a_caller_that_gives_up_takes_the_token_from_nobody(
    services: Services, server: TokenServer, ref: str, clock: FakeClock
) -> None:
    clock.advance(4_000)
    server.slow = 0.3
    connection = await services.gateways.connection(ref.partition("/")[0])
    first = asyncio.create_task(connection.sign_in.ready())
    second = asyncio.create_task(connection.sign_in.ready())
    await asyncio.sleep(0.05)
    first.cancel()
    assert await second


async def test_a_token_that_is_withdrawn_early_is_replaced_once(
    services: Services, server: TokenServer, ref: str, make_call: MakeCall,
    company: tuple[Company, str],
) -> None:  # fmt: skip
    server.withdraw_all()
    before = server.asked
    assert await ask(services, make_call, ref)
    assert server.asked == before + 1

    company[0].audience = "api://another"  # now every token is refused, however new
    with pytest.raises(KeyRejected) as error:
        await ask(services, make_call, ref)
    assert server.asked == before + 2, "one more try, and then it is a real refusal"
    said = str(error.value)
    assert "refused a token that Microsoft Entra ID had just given" in said
    assert "meant for “api://company-gateway”" in said
    assert "eyJ" not in said, "the gateway repeats the token, and that is taken out"


async def test_many_calls_with_a_withdrawn_token_fetch_one_new_one(
    services: Services, server: TokenServer, ref: str, make_call: MakeCall
) -> None:
    server.withdraw_all()
    server.slow = 0.2
    before = server.asked
    assert all(await asyncio.gather(*(ask(services, make_call, ref) for _ in range(20))))
    assert server.asked == before + 1


async def test_no_role_is_another_problem_than_no_token(
    services: Services, ref: str, make_call: MakeCall, company: tuple[Company, str]
) -> None:
    company[0].without_role = True
    with pytest.raises(ModelNotAllowed, match=r"accepted the token .* lacks the role"):
        await ask(services, make_call, ref)


async def test_an_outage_of_the_login_service_is_waited_out(
    services: Services, server: TokenServer, ref: str, make_call: MakeCall, clock: FakeClock
) -> None:
    gateway_id = ref.partition("/")[0]
    clock.advance(3_500)  # in the time for renewal whatever its jitter, with minutes left
    server.down = 503
    for _ in range(3):
        assert await ask(services, make_call, ref), "the old token is still good"
        await asyncio.sleep(0.05)
    shown = (await services.gateways.get(gateway_id)).sign_in
    assert shown.renewal_works is False
    assert "gives no tokens at the moment" in shown.detail

    clock.advance(400)
    with pytest.raises(ModelUnavailable):  # by which a job waits and goes on by itself
        await ask(services, make_call, ref)
    server.down = 0
    assert await ask(services, make_call, ref)
    assert (await services.gateways.get(gateway_id)).sign_in.renewal_works is True


async def test_a_login_service_that_cannot_be_reached_is_an_outage_too(
    services: Services, ref: str, make_call: MakeCall, clock: FakeClock
) -> None:
    clock.advance(4_000)

    def broken(_: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectTimeout("too long")

    services.tokens.http = httpx2.AsyncClient(transport=httpx2.MockTransport(broken))
    with pytest.raises(ModelUnavailable, match="cannot be reached for a new token"):
        await ask(services, make_call, ref)


async def test_a_login_service_that_compresses_its_answers_is_told_from_an_outage(
    services: Services, ref: str, make_call: MakeCall, clock: FakeClock
) -> None:
    clock.advance(4_000)
    for status, error in ((200, KeyRejected), (429, ModelUnavailable)):
        packed = httpx2.Response(status, headers={"content-encoding": "gzip"})
        services.tokens.http = httpx2.AsyncClient(
            transport=httpx2.MockTransport(lambda _, packed=packed: packed),
            event_hooks=limited(lambda _: 1_000),
        )
        with pytest.raises(error, match="turn compression off"):
            await ask(services, make_call, ref)


async def test_after_a_restart_another_process_fetches_its_own(
    services: Services, server: TokenServer, ref: str, make_call: MakeCall, clock: FakeClock
) -> None:
    again = build_services(services.settings, clock)
    async with logins_at(again, server):
        before = server.asked
        assert await ask(again, make_call, ref)
        assert await ask(services, make_call, ref)
        assert server.asked == before + 1
    await again.close()


async def test_two_gateways_with_two_tenants(
    services: Services, server: TokenServer, company: tuple[Company, str], make_call: MakeCall
) -> None:
    other = "99999999-2222-3333-4444-555555555555"
    server.tenants[other] = {CLIENT: "another-secret"}
    refs = []
    for name, tenant, secret in (("One", TENANT, SECRET), ("Two", other, "another-secret")):
        sign_in = ENTRA | {"tenant_id": tenant, "client_secret": secret}
        gateway = await add(services, name, company[1], "custom", sign_in=sign_in)
        refs.append(await priced(services, gateway, MODEL))
    before = server.asked
    for ref in refs:
        await work(services, make_call, ref, steps=2)
    assert server.asked == before
    assert {form["client_secret"] for form in server.forms} == {SECRET, "another-secret"}


@pytest.mark.parametrize(
    ("changes", "said"),
    [
        ({"client_secret": "wrong"}, "client secret is wrong. .*AADSTS7000215"),
        ({"client_secret": ENDED_SECRET}, "client secret has ended.*AADSTS7000222"),
        ({"client_id": CLIENT.replace("a", "b")}, "no application with this.*AADSTS700016"),
        ({"tenant_id": "nobody.example"}, "no such tenant.*AADSTS90002"),
        ({"scope": "api://unknown"}, "Check the scope.*AADSTS500011"),
    ],
)
async def test_the_usual_mistakes_in_plain_words(
    services: Services, company: tuple[Company, str], changes: dict[str, str], said: str
) -> None:
    gateway = await add(services, "Company", company[1], "custom", sign_in=ENTRA | changes)
    assert gateway.status == "error"
    assert re.search(said, gateway.status_detail), gateway.status_detail
    assert ENTRA["client_secret"] not in gateway.status_detail
    assert "Trace ID" not in gateway.status_detail
    assert gateway.sign_in.renewal_works is False


@pytest.mark.parametrize(
    ("changes", "said"),
    [
        ({"tenant_id": "common"}, "no tenant of its own"),
        ({"tenant_id": "x/../y"}, "tenant id"),
        ({"client_id": "my-app"}, "application"),
        ({"scope": ""}, "scope"),
        ({"scope": "a b"}, "one scope only"),
        ({"client_secret": ""}, "client secret, or a certificate"),
        ({"certificate": "nonsense"}, "together, both in PEM form"),
    ],
)
async def test_what_cannot_work_is_refused_before_anybody_is_asked(
    services: Services, server: TokenServer, changes: dict[str, str], said: str
) -> None:
    with pytest.raises(Invalid, match=said):
        await add(services, "C", "https://c.example", "custom", sign_in=ENTRA | changes)
    assert server.asked == 0


async def test_a_certificate_takes_the_place_of_a_secret(
    services: Services, server: TokenServer, company: tuple[Company, str]
) -> None:
    pem, key, thumbprint = certificate()

    def is_right(statement: str) -> bool:
        def raw(part: str) -> bytes:
            return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))

        content, _, signature = statement.rpartition(".")
        header = json.loads(raw(content.partition(".")[0]))
        assert header == {"alg": "PS256", "typ": "JWT", "x5t#S256": thumbprint}
        how = PSS(mgf=MGF1(SHA256()), salt_length=PSS.DIGEST_LENGTH)
        key.public_key().verify(raw(signature), content.encode(), how, SHA256())
        return True

    server.check_statement = is_right
    sign_in = ENTRA | {"client_secret": None, "certificate": pem}
    gateway = await add(services, "Company", company[1], "custom", sign_in=sign_in)
    assert gateway.status == "ok", gateway.status_detail
    assert gateway.sign_in.uses_certificate
    assert "PRIVATE" not in gateway.model_dump_json()

    server.check_statement = lambda _: False
    services.tokens._held.clear()
    refused = await services.gateways.refresh(gateway.id)
    assert "certificate does not match" in refused.status_detail

    issuer = certificate()[0].partition("-----BEGIN CERTIFICATE")[2]
    chain = f"{pem}-----BEGIN CERTIFICATE{issuer}"
    server.check_statement = is_right
    whole = ENTRA | {"client_secret": None, "certificate": chain}
    assert (await add(services, "Chain", company[1], "custom", sign_in=whole)).status == "ok"

    other = certificate()[0].partition("-----BEGIN CERTIFICATE")[2]
    mixed = pem.partition("-----BEGIN CERTIFICATE")[0] + "-----BEGIN CERTIFICATE" + other
    with pytest.raises(Invalid, match="does not belong"):
        await add(services, "X", company[1], "custom", sign_in=ENTRA | {"certificate": mixed})


def certificate() -> tuple[str, rsa.RSAPrivateKey, str]:
    """As one file with both parts, and the thumbprint."""
    key = rsa.generate_private_key(public_exponent=65_537, key_size=2_048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "dobby")])
    start = FakeClock().now()
    made = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(7)
        .not_valid_before(start)
        .not_valid_after(start + timedelta(days=90))
        .sign(key, SHA256())
    )
    pem = serialization.Encoding.PEM
    plain = key.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    both = plain.decode() + made.public_bytes(pem).decode()
    return both, key, encoded(made.fingerprint(SHA256()))


async def test_the_end_of_a_secret_is_announced(
    services: Services, company: tuple[Company, str], clock: FakeClock
) -> None:
    today = clock.now().date()

    async def warning(days: int) -> str:
        sign_in = ENTRA | {"secret_ends_on": today + timedelta(days=days)}
        gateway = await add(services, f"In {days}", company[1], "custom", sign_in=sign_in)
        return gateway.sign_in.warning

    assert await warning(90) == ""
    assert "ends in 12 days, on 2027-01-11" in await warning(12)
    assert "ends today" in await warning(0)
    assert "ended on 2026-12-28" in await warning(-2)


async def test_a_secret_header_goes_along_and_is_seen_by_nobody(
    services: Services, company: tuple[Company, str], make_call: MakeCall
) -> None:
    company[0].subscription_key = "subscription-key-123456"
    with pytest.raises(Invalid, match="secret header"):
        await add(
            services, "C", company[1], "custom", sign_in=ENTRA,
            headers={SUBSCRIPTION: "subscription-key-123456"},
        )  # fmt: skip
    without = await add(services, "Without", company[1], "custom", sign_in=ENTRA)
    assert "wants a subscription key besides the sign-in" in without.status_detail
    gateway = await add(
        services, "Company", company[1], "custom", sign_in=ENTRA,
        secret_headers={SUBSCRIPTION: "subscription-key-123456"},
    )  # fmt: skip
    assert gateway.status == "ok", gateway.status_detail
    assert gateway.secret_headers == [SUBSCRIPTION]
    assert "subscription-key-123456" not in gateway.model_dump_json()
    assert await ask(services, make_call, await priced(services, gateway, MODEL))


async def test_any_other_oauth_server(
    services: Services, server: TokenServer, clock: FakeClock, make_call: MakeCall
) -> None:
    """Asked at the address the person entered, with everything a real process has in between."""
    company = Company(server, audience="models")
    with serving(company.app()) as url, serving(server.app()) as login:
        sign_in: dict[str, Any] = {
            "method": SignInMethod.OAUTH,
            "token_url": f"{login}/oauth/token",
            "client_id": CLIENT,
            "client_secret": SECRET,
            "audience": "models",
        }
        gateway = await add(services, "Okta", f"{url}/v1", "custom", sign_in=sign_in)
        assert gateway.status == "ok", gateway.status_detail
        assert await ask(services, make_call, await priced(services, gateway, MODEL))
        for number, place in enumerate(("header", "form")):  # each server has its own rule
            server.secret_in = place
            named = f"Only {place} {number}"
            strict = await add(services, named, f"{url}/v1", "custom", sign_in=sign_in)
            assert strict.status == "ok", strict.status_detail
        server.asked = 0
        services.tokens._held[strict.id][1].good_until = 0
        assert (await services.gateways.refresh(strict.id)).status == "ok"
        assert server.asked == 1, "what worked before is tried first"
        server.secret_in = "either"
        wrong = await add(
            services, "Wrong", f"{url}/v1", "custom", sign_in=sign_in | {"client_secret": "no"}
        )
        assert "Check the client id and the client secret" in wrong.status_detail


@pytest.mark.parametrize(
    ("url", "said"),
    [
        ("http://login.example.com/token", "https://"),
        ("login.example.com/token", "whole address"),
        ("https://login.example.com/token?client_secret=x", "no query"),
    ],
)
async def test_where_a_secret_may_go(services: Services, url: str, said: str) -> None:
    sign_in = {"method": "oauth", "token_url": url, "client_id": "c", "client_secret": "s"}
    with pytest.raises(Invalid, match=said):
        await add(services, "X", "https://c.example", "custom", sign_in=sign_in)


async def test_the_address_where_clouds_hand_out_credentials_is_never_asked(
    services: Services,
) -> None:
    sign_in = {
        "method": "oauth",
        "token_url": "http://169.254.169.254/token",
        "client_id": "c",
        "client_secret": "s",
    }
    gateway = await add(services, "X", "https://c.example", "custom", sign_in=sign_in)
    assert gateway.status == "error"
    assert "was not asked for a token" in gateway.status_detail


async def test_nothing_secret_is_written_anywhere(
    services: Services, server: TokenServer, ref: str, make_call: MakeCall, clock: FakeClock,
    company: tuple[Company, str], caplog: pytest.LogCaptureFixture,
) -> None:  # fmt: skip
    caplog.set_level(logging.DEBUG)
    clock.advance(4_000)
    await ask(services, make_call, ref)
    company[0].audience = "api://another"
    with pytest.raises(DobbyError):
        await ask(services, make_call, ref)
    tokens = list(server._issued)
    assert len(tokens) >= 3
    async with services.database.session() as session:
        tables = ("gateways", "events", "models", "model_facts", "spend_entries")
        rows = [
            (await session.execute(text(f"select string_agg(t::text, '') from {table} t")))
            .scalar_one_or_none()
            for table in tables
        ]  # fmt: skip
    written = (
        "".join(filter(None, rows))
        + caplog.text
        + repr(await services.gateways.connection(ref.partition("/")[0]))
    )
    for secret in (SECRET, *tokens):
        assert secret not in written


async def test_a_token_is_hidden_after_another_call_has_renewed_it(
    services: Services, server: TokenServer, ref: str, clock: FakeClock
) -> None:
    """A stream runs on with the old one, and what goes wrong in it may repeat that."""
    gateway_id = ref.partition("/")[0]
    running = await services.gateways.connection(gateway_id)
    old = (await running.sign_in.ready()).token  # ty: ignore[missing-attribute]
    clock.advance(4_000)
    await (await services.gateways.connection(gateway_id)).sign_in.ready()
    assert old in running.secrets()


async def test_what_the_token_server_repeats_is_hidden_although_it_is_long(
    services: Services, server: TokenServer, company: tuple[Company, str]
) -> None:
    secret = "s3cret-" * 60  # longer than what is shown of an answer

    def repeats(_: httpx2.Request) -> httpx2.Response:
        said = {"error": "invalid_request", "error_description": f"Not good: {secret}"}
        return httpx2.Response(400, json=said)

    services.tokens.http = httpx2.AsyncClient(transport=httpx2.MockTransport(repeats))
    sign_in = ENTRA | {"client_secret": secret}
    gateway = await add(services, "Company", company[1], "custom", sign_in=sign_in)
    assert "Not good: [key]" in gateway.status_detail
    assert "s3cret" not in gateway.status_detail


async def test_with_and_without_encryption_are_two_servers_to_a_secret(
    services: Services, company: tuple[Company, str]
) -> None:
    gateway = await add(services, "C", company[1], "custom", api_key="key-1234567")
    owner = (await services.people.everyone())[0]
    write = GatewayWrite(name="C", base_url=company[1].replace("http:", "https:"))
    with pytest.raises(Invalid, match="Enter the key again"):
        await services.gateways.change(gateway.id, write, owner)


async def test_a_changed_secret_does_not_live_on_in_an_old_token(
    services: Services, server: TokenServer, ref: str
) -> None:
    gateway: Gateway = await services.gateways.get(ref.partition("/")[0])
    owner = (await services.people.everyone())[0]

    def write(**changes: Any) -> GatewayWrite:
        sign_in = GatewaySignInWrite(**ENTRA | changes)
        return GatewayWrite(name="Company", base_url=gateway.base_url, sign_in=sign_in)

    kept = await services.gateways.change(gateway.id, write(client_secret=None), owner)
    assert kept.status == "ok"
    changed = await services.gateways.change(gateway.id, write(client_secret="wrong"), owner)
    assert changed.status == "error"
    moved = write(client_secret=None)
    moved.base_url = "https://elsewhere.example/v1"
    with pytest.raises(Invalid, match="entered again"):
        await services.gateways.change(gateway.id, moved, owner)
