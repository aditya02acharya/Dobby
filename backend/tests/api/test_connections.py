from dobby.contract import Role
from tests.support.mcp import running_mcp_server
from tests.support.sign_in import act_as_new_person


async def test_connecting_accepting_and_removing(client):
    with running_mcp_server() as site:

        @site.server.tool()
        def close_issue(number: int) -> str:
            """Close an issue."""
            return str(number)

        added = await client.post("/connections", json={"name": "Tracker", "url": site.url})
        assert added.status_code == 201
        connection = added.json()
        assert connection["status"] == "ok"
        [tool] = connection["tools"]
        address = f"/connections/{connection['id']}/tools/close_issue"

        unread = await client.patch(address, json={"accepted": True})
        assert unread.status_code == 409
        assert unread.json()["error"]["detail"] == {"definition_hash": tool["definition_hash"]}
        edit = {"accepted": True, "verb": "publish", "definition_hash": tool["definition_hash"]}
        [accepted] = (await client.patch(address, json=edit)).json()["tools"]
        assert (accepted["accepted"], accepted["verb"]) == (True, "publish")

        assert (await client.post(f"/connections/{connection['id']}/refresh")).status_code == 200
        assert len((await client.get("/connections")).json()) == 1
        assert (await client.delete(f"/connections/{connection['id']}")).status_code == 204
        assert (await client.get("/connections")).json() == []
        assert (await client.delete(f"/connections/{connection['id']}")).status_code == 404


async def test_only_owners_connect_systems(client, services):
    await act_as_new_person(client, services.people, Role.MEMBER)
    assert (await client.get("/connections")).status_code == 200
    added = await client.post("/connections", json={"name": "T", "url": "http://127.0.0.1:9/"})
    assert added.status_code == 403
    assert (await client.delete("/connections/con_1")).status_code == 403
