"""Everything the routes share, and the work that goes on between requests."""

import asyncio
import contextlib
import logging
from collections.abc import AsyncGenerator

from .errors import SandboxError
from .inspection import Inspector
from .isolation import examine
from .models import Isolation
from .processes import adopt_orphans, hide_from_peers
from .runner import Runner
from .settings import Settings
from .workspace import Workspaces

_REAP_EVERY_S = 600
_EXAMINE_EVERY_S = 3600
_RETRY_AFTER_S = 60
_log = logging.getLogger("dobby.sandbox")


class Service:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.workspaces = Workspaces(settings)
        self.runner = Runner(settings)
        self.inspector = Inspector(self.runner)
        self.isolation: Isolation | None = None

    @contextlib.asynccontextmanager
    async def running(self) -> AsyncGenerator[None]:
        adopt_orphans()
        hide_from_peers()
        self.workspaces.prepare()
        chores = [
            asyncio.create_task(self._keep_house()),
            asyncio.create_task(self._keep_examining()),
        ]
        yield
        for chore in chores:
            chore.cancel()
        await self.runner.cancel_all()

    async def _keep_house(self) -> None:
        while True:
            try:
                removed = await asyncio.to_thread(self.workspaces.reap, self.runner.busy_jobs)
                if removed:
                    _log.info("Removed %d unused workspaces", len(removed))
            except OSError:
                _log.exception("Old workspaces could not be removed; trying again later")
            await asyncio.sleep(_REAP_EVERY_S)

    async def _keep_examining(self) -> None:
        while True:
            pause = _EXAMINE_EVERY_S
            try:
                self.isolation = await examine(self.settings, self.runner)
                for problem in self.isolation.problems:
                    _log.warning("Isolation: %s", problem)
            except OSError, SandboxError:
                self.isolation = None  # an old answer may no longer be true
                pause = _RETRY_AFTER_S
                _log.exception("The isolation could not be examined; trying again soon")
            await asyncio.sleep(pause)
