"""HTTP routes: validate, call a service, return contract models.

To add a router: import its module and list it in `ROUTERS`. Every path is served under `/api`.
"""

from fastapi import APIRouter

from . import (
    actions,
    checks,
    connections,
    deliverables,
    desk,
    events,
    files,
    gateways,
    health,
    hooks,
    jobs,
    learning,
    memory,
    models,
    people,
    session,
    settings,
    sources,
    standing,
    system,
)

ROUTERS: tuple[APIRouter, ...] = (
    health.router,
    session.router,
    people.router,
    settings.router,
    files.router,
    gateways.router,
    models.router,
    events.router,
    actions.router,
    checks.router,
    connections.router,
    sources.router,
    deliverables.router,
    memory.router,
    learning.router,
    jobs.router,
    desk.router,
    standing.router,
    hooks.router,
    system.router,
)
