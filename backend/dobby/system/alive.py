"""Whether the worker in this container is alive: `python -m dobby.system.alive`, for Compose.

Compose asks once a minute for as long as Dobby runs, so this loads nothing but the driver of the
database. The rest of Dobby takes seconds to load on a busy computer.
"""

import os
import socket
import sys
from datetime import UTC, datetime, timedelta

import psycopg

EVERY_SECONDS = 10.0  # between two reports of a worker
SILENT_AFTER = timedelta(seconds=4 * EVERY_SECONDS)
_PATIENCE = 5  # seconds for the database to answer
_LAST_SEEN = "SELECT max(seen_at) FROM workers WHERE starts_with(id, %s)"


def is_alive(database_url: str) -> bool:
    """Whether a worker on this host has reported lately."""
    address = database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    try:
        with psycopg.connect(address, connect_timeout=_PATIENCE) as connection:
            row = connection.execute(_LAST_SEEN, [f"{socket.gethostname()}:"]).fetchone()
    except psycopg.Error as error:
        sys.stderr.write(f"No answer about the worker: {type(error).__name__}\n")
        return False
    seen_at = row[0] if row else None
    return seen_at is not None and seen_at > datetime.now(UTC) - SILENT_AFTER


if __name__ == "__main__":
    sys.exit(0 if is_alive(os.environ.get("DOBBY_DATABASE_URL", "")) else 1)
