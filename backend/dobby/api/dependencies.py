"""What route functions ask for by type."""

from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Cookie, Depends, Request

from dobby.contract import Person, Role
from dobby.core.errors import Forbidden, SignInRequired
from dobby.organisation.access import Authority, require_job
from dobby.services import Services

SESSION_COOKIE = "dobby_session"
_RANK = {Role.VIEWER: 0, Role.MEMBER: 1, Role.APPROVER: 2, Role.OWNER: 3}

SessionToken = Annotated[str | None, Cookie(alias=SESSION_COOKIE)]


def _services(request: Request) -> Services:
    return request.app.state.services


ServicesDep = Annotated[Services, Depends(_services)]


async def _current_person(services: ServicesDep, token: SessionToken = None) -> Person:
    session = await services.sessions.resolve(token)
    if session.person is None:
        raise SignInRequired("Sign in to continue.")
    return session.person


CurrentPerson = Annotated[Person, Depends(_current_person)]


def _at_least(role: Role) -> Callable[[Person], Awaitable[Person]]:
    async def check(person: CurrentPerson) -> Person:
        if _RANK[person.role] < _RANK[role]:
            raise Forbidden(f"This needs the role {role}, and yours is {person.role}.")
        return person

    return check


# Each is the current person, once their role has been checked. Authority over one job is separate:
# see `dobby.organisation.access`.
Member = Annotated[Person, Depends(_at_least(Role.MEMBER))]
Approver = Annotated[Person, Depends(_at_least(Role.APPROVER))]
Owner = Annotated[Person, Depends(_at_least(Role.OWNER))]


async def job_viewer(job_id: str, services: ServicesDep, person: CurrentPerson) -> Person:
    async with services.database.session() as session:
        await require_job(session, person, job_id)
    return person


async def _job_editor(job_id: str, services: ServicesDep, person: CurrentPerson) -> Person:
    async with services.database.session() as session:
        await require_job(session, person, job_id, Authority.CHANGE)
    return person


JobEditor = Annotated[Person, Depends(_job_editor)]
