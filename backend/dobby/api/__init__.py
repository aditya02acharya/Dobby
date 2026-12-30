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
    materials,
    memory,
    models,
    people,
    previews,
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
    previews.router,
    memory.router,
    learning.router,
    jobs.router,
    materials.router,
    desk.router,
    standing.router,
    hooks.router,
    system.router,
)
