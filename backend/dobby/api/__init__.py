"""HTTP routes: validate, call a service, return contract models.

To add a router: import its module and list it in `ROUTERS`. Every path is served under `/api`.
"""

from fastapi import APIRouter

from . import events, files, health, people, session, settings

ROUTERS: tuple[APIRouter, ...] = (
    health.router,
    session.router,
    people.router,
    settings.router,
    files.router,
    events.router,
)
