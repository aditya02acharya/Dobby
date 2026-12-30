"""The API process.

`python -m dobby.main` serves it. `python -m dobby.main openapi` prints the schema that the web
app's types are generated from, without needing a database.
"""

import json
import sys
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from types import FrameType
from typing import override

import uvicorn
from fastapi import FastAPI

from dobby import __version__
from dobby.api import ROUTERS
from dobby.api.body_limit import BodyLimit
from dobby.api.errors import UnexpectedErrors, install_error_handlers
from dobby.api.origin import SameOriginOnly
from dobby.contract import ErrorBody
from dobby.core.config import Settings
from dobby.core.logs import configure_logging
from dobby.services import Services, build_services
from dobby.store.migrate import upgrade


class ApiServer(uvicorn.Server):
    """Ends event streams as soon as it is told to stop. Otherwise it would wait for every tab."""

    def __init__(self, config: uvicorn.Config, services: Services) -> None:
        super().__init__(config)
        self._services = services

    @override
    def handle_exit(self, sig: int, frame: FrameType | None) -> None:
        self._services.events.end_streams()
        super().handle_exit(sig, frame)


def create_app(services: Services) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncGenerator[None]:
        await upgrade(services.database)
        await services.prepare()
        yield
        await services.close()

    app = FastAPI(
        title="Dobby",
        version=__version__,
        lifespan=lifespan,
        openapi_url="/api/openapi.json",
        docs_url=None,  # both pages load scripts from another site
        redoc_url=None,
        responses={"4XX": {"model": ErrorBody}, "5XX": {"model": ErrorBody}},
    )
    app.state.services = services
    app.add_middleware(BodyLimit, max_mb=services.settings.max_upload_mb)
    app.add_middleware(SameOriginOnly, allowed_hosts=services.settings.allowed_hosts)
    app.add_middleware(UnexpectedErrors)  # the last one is the outermost
    install_error_handlers(app)
    for router in ROUTERS:
        app.include_router(router, prefix="/api")
    return app


def main() -> None:
    settings = Settings()
    services = build_services(settings)
    app = create_app(services)
    if sys.argv[1:] == ["openapi"]:
        sys.stdout.write(json.dumps(app.openapi(), indent=2) + "\n")
        return
    configure_logging(settings.log_level, services.redactor)
    config = uvicorn.Config(
        app,
        host=settings.host,
        port=settings.port,
        log_config=None,  # ours is already in place
        access_log=False,
        timeout_graceful_shutdown=10,
    )
    ApiServer(config, services).run()


if __name__ == "__main__":
    main()
