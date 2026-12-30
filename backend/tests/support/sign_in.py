"""Acting as a person whose session token the test holds."""

import httpx2

from dobby.api.dependencies import SESSION_COOKIE
from dobby.contract import Person, PersonWrite, Role
from dobby.organisation.people import People

_PASSCODE = "correct horse"


def use_session(client: httpx2.AsyncClient, token: str) -> None:
    """Replaces the cookie jar, which does not send cookies for the host `localhost`."""
    client.cookies.clear()
    client.headers["Cookie"] = f"{SESSION_COOKIE}={token}"


async def act_as_new_person(client: httpx2.AsyncClient, people: People, role: Role) -> Person:
    """Adds somebody with this role and signs them in. The owner gets a passcode first."""
    [owner, *_] = await people.everyone()
    owned = PersonWrite(name=owner.name, role=Role.OWNER, passcode=_PASSCODE)
    await people.change(owner.id, owned, owner)
    person = await people.add(PersonWrite(name="Vic", role=role, passcode=_PASSCODE), owner)
    answer = await client.post("/session", json={"name": person.name, "passcode": _PASSCODE})
    use_session(client, answer.cookies[SESSION_COOKIE])
    return person
