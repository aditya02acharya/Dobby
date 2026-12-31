"""Which limits apply to a job, and what they permit. Code decides this, never a model."""

from collections.abc import Collection, Mapping
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from dobby.contract import EffectiveLimits, Limits, Permission, Settings, Verb
from dobby.core.errors import NotFound
from dobby.organisation.preferences import Preferences
from dobby.sources.domains import belongs_to
from dobby.store.session import Database
from dobby.store.tables import ClauseRow, JobRow

from . import addresses
from .limits import Layer, brief_layer, default_layer, is_stricter, narrow, organisation_layer


class Wanted(Protocol):
    """An action, before or after it has a row."""

    @property
    def verb(self) -> Verb: ...

    @property
    def destination(self) -> str: ...

    @property
    def payload(self) -> Mapping[str, Any]: ...


def limits_of(job: JobRow, settings: Settings, withdrawn: Collection[str]) -> EffectiveLimits:
    """The limits of a job whose row is at hand. `withdrawn` are ids of lines no longer in force."""
    wanted = Limits.model_validate(job.limits)
    brief = [
        brief_layer(line["field"], line["value"], line.get("clause_id"))
        for line in job.brief_limits
        if line.get("clause_id") not in withdrawn
    ]
    return narrow(
        [
            organisation_layer(settings.organisation),
            default_layer(settings.defaults, wanted),
            Layer("job", wanted),
            *brief,
        ]
    )


class Policy:
    def __init__(self, database: Database, preferences: Preferences) -> None:
        self._database = database
        self._preferences = preferences

    async def effective(self, job_id: str) -> EffectiveLimits:
        """The limits in force now, each with the layer that set it.

        Ask each time instead of keeping the result: people change limits while a job runs.
        """
        settings = await self._preferences.get()
        async with self._database.session() as session:
            job = await session.get(JobRow, job_id)
            if job is None:
                raise NotFound("There is no such job.")
            return await limits_in(session, job, settings)

    async def permission(self, job_id: str, verb: Verb, destination: str = "") -> Permission:
        """Whether the job may do this to `destination` (a URL, a host or email addresses)."""
        return permission(await self.effective(job_id), verb, destination)


async def limits_in(session: AsyncSession, job: JobRow, settings: Settings) -> EffectiveLimits:
    """The same for whoever holds the job's row."""
    withdrawn = await session.scalars(
        select(ClauseRow.id).where(ClauseRow.job_id == job.id, ~ClauseRow.active)
    )
    return limits_of(job, settings, set(withdrawn))


def permission(limits: EffectiveLimits, verb: Verb, destination: str = "") -> Permission:
    allowed = limits.permissions.get(verb, Permission.ASK)
    if not destination:
        return allowed
    hosts = addresses.hosts_in(destination)
    if any(belongs_to(host, limits.blocked_domains) for host in hosts):
        return Permission.DENY
    # The list of allowed sites is about where information comes from. A web address beyond it
    # may still be right for an action, so a person decides. It does not concern email.
    beyond = limits.allowed_domains and not addresses.is_email(destination)
    if beyond and not all(belongs_to(host, limits.allowed_domains) for host in hosts):
        return allowed if is_stricter(allowed, Permission.ASK) else Permission.ASK
    return allowed


def refusal(limits: EffectiveLimits, verb: Verb, destination: str) -> str:
    """Why `permission` said no, naming the layer that decided it."""
    if limits.permissions.get(verb) != Permission.DENY:
        return f"{destination} is on the list of blocked sites."
    layer = next(
        (source.layer for source in limits.sources if source.field == f"permissions.{verb}"), ""
    )
    whose = {
        "organisation": "The organisation does",
        "default": "The default limits do",
        "brief": "The request does",
    }.get(layer, "The limits of this job do")
    return f"{whose} not permit this job to {verb}."


_WEB_REQUEST = "web_request"


def for_action(limits: EffectiveLimits, tool: str, wanted: Wanted) -> tuple[Permission, str]:
    """Whether this action may happen, and why not when it may not.

    Only the agent says what a web request does at the other end. So its word never counts for the
    request: it has to be permitted as sharing, as a change when its method makes one, and as what
    the agent calls it, and then a person reads it, whatever is permitted without asking.
    """
    verbs = [wanted.verb]
    if tool == _WEB_REQUEST:
        makes_a_change = wanted.payload.get("method") != "POST"
        verbs = [Verb.SHARE, *([Verb.CHANGE] if makes_a_change else []), wanted.verb]
    for verb in verbs:
        if permission(limits, verb, wanted.destination) == Permission.DENY:
            return Permission.DENY, refusal(limits, verb, wanted.destination)
    if tool == _WEB_REQUEST:
        return Permission.ASK, ""
    return permission(limits, wanted.verb, wanted.destination), ""
