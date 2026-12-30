"""A worker in a process of its own, so that a test can kill it.

`DOBBY_TEST_DIE` names a moment at which it kills itself, for the moments that no test can hit
from outside: `before_gate` and `after_gate`, around the decision that ends a job.
"""

import asyncio
import os
import signal

from dobby.checks import Gate
from dobby.contract import EndedBy, Outcome
from dobby.core.config import Settings
from dobby.engine.assembly import build_kit
from dobby.engine.supervisor import Supervisor
from dobby.services import build_services

from .harness import with_few_checks

_LEASE_SECONDS = 5.0  # so that nobody has to wait long for the next worker


def _die() -> None:
    os.kill(os.getpid(), signal.SIGKILL)


def _dying_at(gate: Gate, moment: str) -> None:
    decide = gate.decide

    async def decide_and_die(
        job_id: str, *, epoch: int | None = None, ended_by: EndedBy = EndedBy.HANDED_IN
    ) -> Outcome:
        if moment == "before_gate":
            _die()
        outcome = await decide(job_id, epoch=epoch, ended_by=ended_by)
        _die()
        return outcome

    gate.decide = decide_and_die


async def main() -> None:
    services = with_few_checks(build_services(Settings()))
    if moment := os.environ.get("DOBBY_TEST_DIE"):
        _dying_at(services.gate, moment)
    kit = build_kit(services, lease_seconds=_LEASE_SECONDS)
    await Supervisor(kit, look_every=0.1).run()


if __name__ == "__main__":
    asyncio.run(main())
