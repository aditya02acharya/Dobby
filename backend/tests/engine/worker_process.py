"""A worker in a process of its own, so that a test can kill it.

`DOBBY_TEST_DIE` names a moment at which it kills itself, for those that no test can hit from
outside: `before_gate` and `after_gate`, around the decision that ends a job, and those of
`_BEFORE`: the calls of an answer, and what a person said on its way to the assistants.
"""

import asyncio
import os
import signal
from collections.abc import Callable
from itertools import count
from typing import Any

from dobby.checks import Gate
from dobby.checks.gate import Made
from dobby.contract import EndedBy, Outcome
from dobby.core.config import Settings
from dobby.engine import assistant, inbox, work
from dobby.engine.assembly import build_kit
from dobby.engine.crew import Crew
from dobby.engine.supervisor import Supervisor
from dobby.services import build_services

from .harness import with_few_checks

_LEASE_SECONDS = 5.0  # so that nobody has to wait long for the next worker

_waits = count(1)
# Which call it dies at instead of making it.
_BEFORE: dict[str, tuple[Any, str, Callable[..., bool]]] = {
    "read_file": (work, "run_calls", lambda hold, turn, calls, room: calls[0].tool == "read_file"),
    "routed": (inbox, "_act_on", lambda crew, routed: routed.wakes_lead),
    "word_read": (assistant, "equip", lambda hold, job, strand, *_: strand.told_seq > 0),
    "last_look": (assistant, "end_assistant", lambda s, events, strand, *_: strand.told_seq > 0),
    "reported": (Crew, "_leave", lambda crew, strand_id: True),
    "waiting": (Crew, "wait", lambda crew: next(_waits) == 2),
}


def _die() -> None:
    os.kill(os.getpid(), signal.SIGKILL)


def _dying_before(owner: Any, name: str, is_the_one: Callable[..., bool]) -> None:
    original = getattr(owner, name)

    def call(*arguments: Any, **more: Any) -> Any:
        if is_the_one(*arguments):
            _die()
        return original(*arguments, **more)

    setattr(owner, name, call)


def _dying_around(gate: Gate, moment: str) -> None:
    decide = gate.decide

    async def decide_and_die(
        job_id: str,
        *,
        epoch: int | None = None,
        ended_by: EndedBy = EndedBy.HANDED_IN,
        made: Made | None = None,
    ) -> Outcome:
        if moment == "before_gate":
            _die()
        outcome = await decide(job_id, epoch=epoch, ended_by=ended_by, made=made)
        _die()
        return outcome

    gate.decide = decide_and_die


async def main() -> None:
    services = with_few_checks(build_services(Settings()))
    moment = os.environ.get("DOBBY_TEST_DIE", "")
    if moment in _BEFORE:
        _dying_before(*_BEFORE[moment])
    elif moment:
        _dying_around(services.gate, moment)
    kit = build_kit(services, lease_seconds=_LEASE_SECONDS)
    await Supervisor(kit, look_every=0.1).run()


if __name__ == "__main__":
    asyncio.run(main())
