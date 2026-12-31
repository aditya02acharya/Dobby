import asyncio
import re
from pathlib import Path

import pytest
from sqlalchemy import text

from dobby.core.errors import Conflict
from dobby.store.tables import PersonRow
from tests.support.sign_in import use_session


async def add(client, name: str, role: str, passcode: str | None = None):
    return await client.post("/people", json={"name": name, "role": role, "passcode": passcode})


@pytest.fixture
async def owner(client) -> dict:
    """The first owner, who has just chosen a passcode and is signed in."""
    [person] = (await client.get("/people")).json()
    response = await client.put(
        f"/people/{person['id']}",
        json={"name": "Ann", "role": "owner", "passcode": "correct horse"},
    )
    assert response.status_code == 200
    return response.json()


async def sign_in(client, name: str, passcode: str):
    return await client.post("/session", json={"name": name, "passcode": passcode})


async def test_without_passcodes_everything_is_done_as_the_owner(client):
    session = (await client.get("/session")).json()
    assert session["needs_sign_in"] is False
    assert session["person"]["role"] == "owner"
    assert (await client.get("/settings")).status_code == 200


async def test_the_first_passcode_makes_everyone_else_sign_in(client, owner):
    assert (await client.get("/session")).json()["person"]["name"] == "Ann"  # still signed in
    client.cookies.clear()
    assert (await client.get("/session")).json() == {"person": None, "needs_sign_in": True}
    refused = await client.get("/settings")
    assert refused.status_code == 401
    assert refused.json()["error"]["code"] == "sign_in_required"
    assert (await sign_in(client, "ann", "correct horse")).json()["person"]["name"] == "Ann"
    assert (await client.get("/settings")).status_code == 200


async def test_the_cookie_is_out_of_reach_of_scripts_and_other_sites(client, owner):
    cookie = (await sign_in(client, "Ann", "correct horse")).headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    assert "secure" not in cookie  # a browser would not send it back to http://localhost


async def test_the_cookie_stays_on_https_when_the_page_does(client, owner):
    """Dobby itself hears plain http from the proxy in front of it."""
    response = await client.post(
        "/session",
        json={"name": "Ann", "passcode": "correct horse"},
        headers={"Origin": "https://localhost"},
    )
    assert "secure" in response.headers["set-cookie"].lower()


async def test_signing_out_ends_the_session_on_the_server(client, owner):
    token = client.cookies["dobby_session"]
    use_session(client, token)
    assert (await client.get("/settings")).status_code == 200
    assert (await client.delete("/session")).status_code == 204
    use_session(client, token)
    assert (await client.get("/settings")).status_code == 401


async def test_a_session_ends_after_a_month(client, owner, clock):
    clock.advance(31 * 24 * 3600)
    assert (await client.get("/settings")).status_code == 401


async def test_a_new_passcode_ends_the_persons_other_sessions(client, owner):
    old = client.cookies["dobby_session"]
    await client.put(
        f"/people/{owner['id']}",
        json={"name": "Ann", "role": "owner", "passcode": "battery staple"},
    )
    assert (await client.get("/settings")).status_code == 200
    use_session(client, old)
    assert (await client.get("/settings")).status_code == 401


async def test_guessing_is_slowed_down(client, owner, clock):
    for _ in range(5):
        assert (await sign_in(client, "Ann", "wrong passcode")).status_code == 401
    locked = await sign_in(client, "Ann", "correct horse")
    assert locked.status_code == 429
    assert locked.json()["error"]["detail"] == {"retry_after_seconds": 30}
    clock.advance(31)
    assert (await sign_in(client, "Ann", "correct horse")).status_code == 200


async def test_the_way_out_of_a_lock_that_the_manual_gives(client, owner, services):
    page = (Path(__file__).parents[3] / "docs" / "OPERATIONS.md").read_text(encoding="utf-8")
    [statement] = re.findall(r'-c "(UPDATE people SET failed_sign_ins[^"]+)"', page)
    for _ in range(6):
        await sign_in(client, "Ann", "wrong passcode")
    assert (await sign_in(client, "Ann", "correct horse")).status_code == 429
    async with services.database.session() as session:
        await session.execute(text(statement))
    assert (await sign_in(client, "Ann", "correct horse")).status_code == 200


async def test_guesses_made_at_once_are_slowed_down_too(client, owner):
    guesses = [sign_in(client, "Ann", f"wrong passcode {number}") for number in range(30)]
    answers = [response.status_code for response in await asyncio.gather(*guesses)]
    assert answers.count(401) == 5
    assert answers.count(429) == 25


async def test_a_passcode_replaced_during_sign_in_opens_no_session(client, owner, services):
    async with services.database.session() as session:
        old = (await session.get_one(PersonRow, owner["id"])).passcode_hash
    write = {"name": "Ann", "role": "owner", "passcode": "battery staple"}
    await client.put(f"/people/{owner['id']}", json=write)
    with pytest.raises(Conflict):
        await services.sessions.start(owner["id"], proven=old)


@pytest.mark.parametrize("name", ["Élodie", "İpek", "Ωmega"])
async def test_a_name_in_any_script_can_sign_in(client, owner, name):
    assert (await add(client, name, "member", "member passcode")).status_code == 201
    assert (await sign_in(client, f" {name} ", "member passcode")).status_code == 200


async def test_an_unknown_name_and_a_missing_passcode_look_like_a_wrong_one(client, owner):
    await add(client, "Ben", "viewer")
    messages = {
        (await sign_in(client, name, passcode)).json()["error"]["message"]
        for name, passcode in [("Ann", "wrong"), ("Nobody", "wrong"), ("Ben", ""), ("Ben", "x")]
    }
    assert len(messages) == 1


async def test_roles_limit_what_a_person_may_do(client, owner):
    await add(client, "Ben", "member", "member passcode")
    settings = (await client.get("/settings")).json()
    await sign_in(client, "Ben", "member passcode")
    assert (await client.get("/settings")).status_code == 200
    refused = await client.put("/settings", json=settings)
    assert refused.status_code == 403
    assert refused.json()["error"]["message"] == "This needs the role owner, and yours is member."


async def test_nobody_can_be_locked_out(client):
    [first] = (await client.get("/people")).json()
    member = await add(client, "Ben", "member", "member passcode")
    assert member.status_code == 409  # the owner could not have signed in afterwards
    demoted = await client.put(f"/people/{first['id']}", json={"name": "Ann", "role": "member"})
    assert demoted.status_code == 409
    assert (await client.delete(f"/people/{first['id']}")).status_code == 409
    assert (await client.get("/people")).json() == [first]


async def test_removing_the_last_passcode_does_not_open_the_door(client, owner):
    await add(client, "Ben", "owner")  # has no passcode
    refused = await client.delete(f"/people/{owner['id']}")
    assert refused.status_code == 409
    client.cookies.clear()
    assert (await client.get("/settings")).status_code == 401


async def test_names_are_unique_and_not_blank(client):
    assert (await add(client, "Ben", "viewer")).status_code == 201
    assert (await add(client, " ben ", "viewer")).status_code == 409
    assert (await add(client, "  ", "viewer")).status_code == 422
    assert (await client.delete("/people/per_missing")).status_code == 404
