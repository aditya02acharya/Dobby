"""The worker process: it does the jobs, starts standing work and tidies up.

`python -m dobby.worker` runs until it is told to stop. `python -m dobby.worker health` says
whether the worker in this container is alive, for Compose. Several workers may run side by side.
"""

import asyncio
import logging
import signal
import socket
import sys
from collections.abc import Awaitable, Callable
from datetime import timedelta

from sqlalchemy import select

from dobby.core.config import Settings
from dobby.core.logs import configure_logging
from dobby.engine.assembly import build_kit
from dobby.engine.supervisor import Supervisor
from dobby.services import Services, build_services
from dobby.store.migrate import wait_for_schema
from dobby.store.tables import WorkerRow
from dobby.system.heartbeat import EVERY_SECONDS

log = logging.getLogger("dobby.worker")

_SCHEDULE_EVERY = 5.0
_RENDER_EVERY = 5.0
_HOUSEKEEPING_EVERY = 60.0
_GARBAGE_EVERY = 3_600.0


async def run(services: Services, stop: asyncio.Event) -> None:
    """Work until `stop` is set, then let steps under way end and give back every lease."""
    supervisor = Supervisor(build_kit(services))
    chores = [
        asyncio.create_task(_regularly(name, seconds, chore))
        for name, seconds, chore in _chores(services)
    ]
    working = asyncio.create_task(supervisor.run())
    try:
        await _first_of(working, stop)
        supervisor.stop()
        await working
    finally:
        for chore in chores:
            chore.cancel()
        await asyncio.gather(*chores, return_exceptions=True)
        await services.heartbeat.stop()


async def _first_of(task: asyncio.Task[None], stop: asyncio.Event) -> None:
    """Wait until the task has ended or `stop` is set."""
    stopping = asyncio.create_task(stop.wait())
    await asyncio.wait({task, stopping}, return_when=asyncio.FIRST_COMPLETED)
    stopping.cancel()


type Chore = Callable[[], Awaitable[object]]


def _chores(services: Services) -> list[tuple[str, float, Chore]]:
    """Each in a task of its own, so that a slow one holds up nothing else."""

    return [
        ("heartbeat", EVERY_SECONDS, services.heartbeat.beat),
        ("standing work", _SCHEDULE_EVERY, services.scheduler.run_due),
        ("rendering", _RENDER_EVERY, services.deliverables.render_waiting),
        ("unsettled costs", _HOUSEKEEPING_EVERY, services.budget.recover),
        ("receipts", _HOUSEKEEPING_EVERY, services.receipts.collect),
        ("old approvals", _HOUSEKEEPING_EVERY, services.actions.expire),
        ("old jobs", _HOUSEKEEPING_EVERY, services.jobs.expire),
        ("old deliveries", _HOUSEKEEPING_EVERY, services.scheduler.forget_old_deliveries),
        ("old workspaces", _HOUSEKEEPING_EVERY, services.workspaces.clear_deleted),
        ("models", _HOUSEKEEPING_EVERY, services.gateways.refresh_stale),
        ("learning", _HOUSEKEEPING_EVERY, services.upkeep.run_due),
        ("garbage", _GARBAGE_EVERY, services.garbage.run),
    ]


async def _regularly(name: str, seconds: float, chore: Chore) -> None:
    problem = ""
    while True:
        try:
            await chore()
            if problem:
                log.info("The chore “%s” works again", name)
            problem = ""
        except Exception as error:
            # The database may be restarting, or a neighbour may be down. The next round is soon.
            if repr(error) != problem:  # once, or a lasting fault would drown everything else
                log.exception("The chore “%s” failed and will be tried again", name)
            problem = repr(error)
        await asyncio.sleep(seconds)


async def is_alive(services: Services) -> bool:
    """Whether a worker on this host has reported lately."""
    async with services.database.session() as session:
        seen_at = await session.scalar(
            select(WorkerRow.seen_at)
            .where(WorkerRow.id.startswith(f"{socket.gethostname()}:", autoescape=True))
            .order_by(WorkerRow.seen_at.desc())
            .limit(1)
        )
    oldest = services.clock.now() - timedelta(seconds=4 * EVERY_SECONDS)
    return seen_at is not None and seen_at > oldest


async def _serve(services: Services) -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for number in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(number, stop.set)
    try:
        starting = asyncio.create_task(_prepare(services))
        await _first_of(starting, stop)
        if starting.done():
            await starting
            log.info("The worker is ready")
            await run(services, stop)
        else:
            starting.cancel()
            await asyncio.gather(starting, return_exceptions=True)
        log.info("The worker has stopped")
    finally:
        await services.close()


async def _prepare(services: Services) -> None:
    await wait_for_schema(services.database)
    await services.prepare()


async def _check_health(services: Services) -> int:
    try:
        return 0 if await is_alive(services) else 1
    finally:
        await services.database.close()


def main() -> None:
    settings = Settings()
    services = build_services(settings)
    configure_logging(settings.log_level, services.redactor)
    if sys.argv[1:] == ["health"]:
        sys.exit(asyncio.run(_check_health(services)))
    asyncio.run(_serve(services))


if __name__ == "__main__":
    main()
