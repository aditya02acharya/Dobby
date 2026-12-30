"""Webhooks: other systems setting off standing work.

What arrives is only written down here, so that the sender gets its answer at once and repeats
nothing. The scheduler starts the work.
"""

import json
from collections.abc import Iterable
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from dobby.core.canonical import sha256, to_json
from dobby.core.clock import Clock
from dobby.core.errors import Conflict, Invalid, NotFound, TooManyAttempts
from dobby.core.ids import new_id
from dobby.store.session import Database
from dobby.store.tables import StandingWorkRow, TriggerDeliveryRow

MAX_PAYLOAD_BYTES = 256 * 1024
_MOST_WAITING = 200  # about one a minute, until three runs that nobody answered pause the work
_LONGEST_ID = 200
_MOST_LEVELS = 100
_TOO_DEEP = "The JSON is nested too deeply."


class Hooks:
    def __init__(self, database: Database, clock: Clock) -> None:
        self._database = database
        self._clock = clock

    async def receive(self, token: str, delivery_id: str | None, body: bytes) -> None:
        """Note one delivery. The sender repeating the same `delivery_id` changes nothing.

        Without an id every delivery counts, because two equal messages can be two events.
        """
        payload = _payload(body)
        key = f"hook:{(delivery_id or new_id('dlv'))[:_LONGEST_ID]}"
        async with self._database.session() as session:
            row = await session.scalar(
                select(StandingWorkRow)
                .where(StandingWorkRow.hook_token_hash == sha256(token.encode()))
                .with_for_update(key_share=True)
            )
            if row is None:
                raise NotFound("There is nothing at this address.")
            # When Dobby paused it, somebody will look at it, and then what came meanwhile runs.
            if not row.active and row.paused_at is None:
                raise Conflict("This work has ended or is turned off, so nothing was started.")
            delivery = TriggerDeliveryRow
            waiting = await session.scalar(
                select(func.count()).where(
                    delivery.standing_id == row.id, delivery.started_at.is_(None)
                )
            )
            if (waiting or 0) >= _MOST_WAITING:
                raise TooManyAttempts(
                    f"{_MOST_WAITING} deliveries already wait for their run. Send this one again "
                    "later."
                )
            await session.execute(
                insert(delivery)
                .values(
                    id=new_id("trg"),
                    standing_id=row.id,
                    delivery_key=key,
                    payload=payload,
                    at=self._clock.now(),
                    told=False,
                )
                .on_conflict_do_nothing()
            )


def _payload(body: bytes) -> dict[str, Any]:
    if not body.strip():
        return {}
    try:
        content = json.loads(body, parse_constant=_not_json)
        to_json(content)  # finds numbers that are too large for JSON to hold
    except ValueError as error:  # also when it is not text
        raise Invalid("The body of a webhook must be JSON.") from error
    except RecursionError as error:
        raise Invalid(_TOO_DEEP) from error
    _require_shallow(content)
    return {"payload": content}


def _not_json(name: str) -> None:
    """Python reads NaN and Infinity, which are not JSON and which the database refuses."""
    raise ValueError(f"{name} is not JSON")


def _require_shallow(content: Any) -> None:
    """Whatever handles the content later goes through it recursively."""
    level = [content]
    for _ in range(_MOST_LEVELS):
        level = [inner for value in level for inner in _within(value)]
    if level:
        raise Invalid(_TOO_DEEP)


def _within(value: Any) -> Iterable[Any]:
    if isinstance(value, dict):
        return value.values()
    return value if isinstance(value, list) else ()
