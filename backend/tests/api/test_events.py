import asyncio
import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import httpx2

from dobby.contract import Person, PersonWrite, Role
from tests.support.rows import job_row


@asynccontextmanager
async def stream(url: str, **request) -> AsyncGenerator[AsyncGenerator[dict]]:
    async with (
        httpx2.AsyncClient() as client,
        client.stream("GET", f"{url}/events", **request) as r,
    ):
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        yield _messages(r)


async def _messages(response: httpx2.Response) -> AsyncGenerator[dict]:
    fields: dict = {}
    async for line in response.aiter_lines():
        if line:
            name, _, value = line.partition(":")
            fields[name] = value.removeprefix(" ")
        elif fields:
            yield fields
            fields = {}


async def next_(messages: AsyncGenerator[dict]) -> dict:
    async with asyncio.timeout(5):
        return await anext(messages)


async def append(services, job_id: str | None = None, **data) -> int:
    async with services.database.session() as session:
        return await services.events.append(session, job_id, "milestone", data)


async def test_a_new_tab_starts_from_now_and_learns_where_now_is(services, server_url):
    before = await append(services)
    async with stream(server_url) as messages:
        ready = await next_(messages)
        assert (ready["event"], ready["id"]) == ("ready", str(before))
        after = await append(services, note="new")
        message = await next_(messages)
        assert message["id"] == str(after)
        body = json.loads(message["data"])
        assert (body["seq"], body["type"], body["data"]) == (after, "milestone", {"note": "new"})


async def test_a_reconnecting_tab_continues_where_it_stopped(services, server_url):
    seqs = [await append(services) for _ in range(4)]
    # A browser repeats the old address and adds the header, so the header has to win.
    async with stream(
        server_url, params={"after": 0}, headers={"Last-Event-ID": str(seqs[1])}
    ) as messages:
        await next_(messages)
        assert [(await next_(messages))["id"] for _ in range(2)] == [str(s) for s in seqs[2:]]


async def test_live_text_has_no_id_so_it_is_never_resumed_from(services, server_url):
    async with stream(server_url) as messages:
        await next_(messages)
        await asyncio.sleep(0.2)
        await services.events.live("job_1", "draft", {"text": "Once"})
        message = await next_(messages)
        assert message["event"] == "live"
        assert "id" not in message
        assert json.loads(message["data"]) == {
            "job_id": "job_1", "kind": "draft", "data": {"text": "Once"},
        }  # fmt: skip


async def test_a_person_hears_only_about_jobs_they_may_see(services, server_url):
    [owner] = await services.people.everyone()
    write = PersonWrite(name="Owner", role=Role.OWNER, passcode="correct horse")
    await services.people.change(owner.id, write, owner)
    ben = await services.people.add(
        PersonWrite(name="Ben", role=Role.MEMBER, passcode="member passcode"), owner
    )
    async with services.database.session() as session:
        hidden, own = job_row(), job_row(requested_by_id=ben.id)
        session.add_all([hidden, own])
    cookies = {"Cookie": f"dobby_session={await services.sessions.start(ben.id)}"}
    async with stream(server_url, headers=cookies) as messages:
        await next_(messages)
        await append(services, hidden.id)
        await services.events.live(hidden.id, "draft", {"text": "private"})
        await asyncio.sleep(0.3)
        seq = await append(services, own.id)
        assert (await next_(messages))["id"] == str(seq)


async def _signed_in_as_member(services) -> tuple[Person, str]:
    [owner] = await services.people.everyone()
    write = PersonWrite(name="Owner", role=Role.OWNER, passcode="correct horse")
    await services.people.change(owner.id, write, owner)
    ben = await services.people.add(
        PersonWrite(name="Ben", role=Role.MEMBER, passcode="member passcode"), owner
    )
    return ben, await services.sessions.start(ben.id)


async def test_nothing_is_told_after_signing_out(services, server_url):
    ben, token = await _signed_in_as_member(services)
    async with services.database.session() as session:
        own = job_row(requested_by_id=ben.id)
        session.add(own)
    async with stream(server_url, headers={"Cookie": f"dobby_session={token}"}) as messages:
        await next_(messages)
        await append(services, own.id)
        assert json.loads((await next_(messages))["data"])["job_id"] == own.id
        await services.sessions.end(token)
        await append(services, own.id)
        async with asyncio.timeout(3):
            assert [message async for message in messages] == []


async def test_signing_out_ends_every_tab_of_that_browser_and_no_other(services, server_url):
    ben, token = await _signed_in_as_member(services)
    elsewhere = await services.sessions.start(ben.id)

    def tab(session: str):
        return stream(server_url, headers={"Cookie": f"dobby_session={session}"})

    async with tab(token) as one, tab(token) as two, tab(elsewhere) as phone:
        for messages in (one, two, phone):
            await next_(messages)
        await services.sessions.end(token)
        seq = await append(services)
        assert (await next_(phone))["id"] == str(seq)
        async with asyncio.timeout(3):
            assert [[each async for each in messages] for messages in (one, two)] == [[], []]


async def test_who_changed_something_for_everybody_is_told_to_owners_only(services, server_url):
    _, token = await _signed_in_as_member(services)
    async with stream(server_url, headers={"Cookie": f"dobby_session={token}"}) as messages:
        await next_(messages)
        await services.preferences.put(await services.preferences.get(), "Owner")
        event = json.loads((await next_(messages))["data"])
        assert (event["type"], event["actor"]) == ("settings.changed", "")
    async with stream(server_url, headers=await _as_owner(services)) as messages:
        await next_(messages)
        await services.preferences.put(await services.preferences.get(), "Owner")
        assert json.loads((await next_(messages))["data"])["actor"] == "Owner"


async def _as_owner(services) -> dict[str, str]:
    owner = next(each for each in await services.people.everyone() if each.role == Role.OWNER)
    return {"Cookie": f"dobby_session={await services.sessions.start(owner.id)}"}


async def test_a_long_stream_ends_so_that_the_person_is_checked_again(
    services, server_url, monkeypatch
):
    monkeypatch.setattr("dobby.api.events._LONGEST_STREAM", 0.3)
    async with stream(server_url) as messages:
        await next_(messages)
        async with asyncio.timeout(3):
            assert [message async for message in messages] == []


async def test_a_change_of_people_makes_every_tab_prove_itself_again(services, server_url):
    [owner] = await services.people.everyone()
    async with stream(server_url) as messages:
        await next_(messages)
        write = PersonWrite(name="Owner", role=Role.OWNER, passcode="correct horse")
        await services.people.change(owner.id, write, owner)
        async with asyncio.timeout(3):
            rest = [json.loads(message["data"])["type"] async for message in messages]
    assert rest == ["settings.changed"]


async def test_a_slow_reader_does_not_break_the_end_of_a_long_stream(
    services, server_url, monkeypatch, caplog
):
    monkeypatch.setattr("dobby.api.events._LONGEST_STREAM", 0.5)
    for _ in range(200):  # more than the sockets between us hold
        await append(services, text="x" * 50_000)
    url = urlsplit(server_url)
    reader, writer = await asyncio.open_connection("127.0.0.1", url.port, limit=1000)
    writer.write(
        b"GET /api/events?after=0 HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n"
    )
    await asyncio.sleep(1)
    async with asyncio.timeout(10):
        while await reader.read(100_000):
            pass
    writer.close()
    assert [record.message for record in caplog.records if record.levelname == "ERROR"] == []


async def test_a_number_from_a_replaced_database_starts_again_from_now(services, server_url):
    async with stream(server_url, params={"after": 9_000}) as messages:
        assert (await next_(messages))["id"] == "0"
        seq = await append(services)
        assert (await next_(messages))["id"] == str(seq)


async def test_open_streams_do_not_hold_up_a_shutdown(services, server_url):
    async with stream(server_url) as messages:
        await next_(messages)
        services.events.end_streams()
        async with asyncio.timeout(1):
            assert [message async for message in messages] == []


async def test_a_stream_needs_a_signed_in_person(services, server_url):
    [owner] = await services.people.everyone()
    write = PersonWrite(name="Owner", role=Role.OWNER, passcode="correct horse")
    await services.people.change(owner.id, write, owner)
    async with httpx2.AsyncClient() as client:
        assert (await client.get(f"{server_url}/events")).status_code == 401
