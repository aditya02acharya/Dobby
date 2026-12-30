"""A worker in a process of its own, so that a test can kill it."""

import asyncio

from dobby.core.config import Settings
from dobby.engine.assembly import build_kit
from dobby.engine.supervisor import Supervisor
from dobby.services import build_services

from .harness import with_few_checks

_LEASE_SECONDS = 5.0  # so that nobody has to wait long for the next worker


async def main() -> None:
    services = with_few_checks(build_services(Settings()))
    kit = build_kit(services, lease_seconds=_LEASE_SECONDS)
    await Supervisor(kit, look_every=0.1).run()


if __name__ == "__main__":
    asyncio.run(main())
