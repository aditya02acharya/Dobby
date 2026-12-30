"""One stream for each open tab, telling it what changed."""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterable
from contextlib import aclosing
from typing import Annotated, TypeIs

from fastapi import APIRouter, Header
from fastapi.sse import EventSourceResponse, ServerSentEvent
from sqlalchemy import select

from dobby.contract import LiveEvent, Person, Role, TraceEvent
from dobby.organisation.access import visible_to
from dobby.services import Services
from dobby.store.tables import JobRow

from .dependencies import CurrentPerson, ServicesDep, SessionToken

router = APIRouter(tags=["events"])

_LONGEST_STREAM = 300.0  # seconds; reconnecting checks again who the person is


@router.get(
    "/events",
    response_class=EventSourceResponse,
    responses={200: {"model": TraceEvent | LiveEvent}},  # puts both in the web app's types
)
async def events(
    services: ServicesDep,
    person: CurrentPerson,
    token: SessionToken = None,
    after: int | None = None,
    last_event_id: Annotated[int | None, Header()] = None,
) -> AsyncIterable[ServerSentEvent]:
    """Stored events carry their number as the SSE id, so a browser resumes where it stopped.

    The stream begins with `ready`, whose id is the starting point. Without it, a connection lost
    before the first event would resume from a later moment and miss what came between.

    It ends when the person signs out, or when people change, and the page then asks again.
    """
    head = await services.events.head()
    asked = last_event_id if last_event_id is not None else after
    # A number from the future means that the database was restored or replaced.
    start = head if asked is None else min(asked, head)
    yield ServerSentEvent(event="ready", id=str(start), raw_data="{}", retry=1000)
    ends_at = asyncio.get_running_loop().time() + _LONGEST_STREAM
    async with aclosing(services.events.stream(start)) as stream:
        while event := await _next(stream, ends_at):
            if _people_changed(event):  # this person's role or sessions may be what changed
                yield _stored(event, person)
                return
            if (await services.sessions.resolve(token)).person != person:
                return
            if not await _may_see(services, person, event.job_id):
                continue
            if isinstance(event, LiveEvent):
                yield ServerSentEvent(data=event, event="live")
            else:
                yield _stored(event, person)


def _people_changed(event: TraceEvent | LiveEvent) -> TypeIs[TraceEvent]:
    return (
        isinstance(event, TraceEvent)
        and event.type == "settings.changed"
        and event.data.get("part") == "people"
    )


def _stored(event: TraceEvent, person: Person) -> ServerSentEvent:
    """What concerns no job goes to everybody. Who did it is for owners to know."""
    if event.job_id is None and person.role != Role.OWNER:
        event = event.model_copy(update={"actor": ""})
    return ServerSentEvent(data=event, id=str(event.seq))


async def _next(
    stream: AsyncGenerator[TraceEvent | LiveEvent], ends_at: float
) -> TraceEvent | LiveEvent | None:
    """The next event, or None when the stream is over or has lasted long enough.

    The time limit covers this wait only. Around a `yield` it would also cancel the server while
    it sends to a slow reader.
    """
    try:
        async with asyncio.timeout_at(ends_at):
            return await anext(stream, None)
    except TimeoutError:
        return None


async def _may_see(services: Services, person: Person, job_id: str | None) -> bool:
    if job_id is None or person.role == Role.OWNER:
        return True
    async with services.database.session() as session:
        query = select(JobRow.id).where(JobRow.id == job_id, visible_to(person))
        return await session.scalar(query) is not None
