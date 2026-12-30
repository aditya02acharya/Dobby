"""What Compose asks the worker's container once in a while, on computers that are busy."""

import socket
import subprocess
import sys

import pytest

from dobby.core.clock import SystemClock
from dobby.store.tables import WorkerRow
from dobby.system.alive import SILENT_AFTER, is_alive


def test_asking_loads_nothing_of_dobby_but_itself() -> None:
    listing = "import sys, dobby.system.alive; print(*sys.modules)"
    asked = subprocess.run(
        [sys.executable, "-c", listing], capture_output=True, text=True, check=True
    )
    loaded = set(asked.stdout.split())
    assert {name for name in loaded if name.startswith("dobby")} == {
        "dobby", "dobby.system", "dobby.system.alive",
    }  # fmt: skip
    assert not loaded & {"sqlalchemy", "pydantic", "fastapi", "openai"}


@pytest.mark.parametrize(
    ("host", "silence", "alive"),
    [(socket.gethostname(), 0, True), (socket.gethostname(), 1, False), ("another", 0, False)],
)
async def test_only_a_recent_report_from_this_container_counts(
    services, database_url: str, host: str, silence: int, alive: bool
) -> None:
    now = SystemClock().now()
    seen = now - silence * SILENT_AFTER
    async with services.database.session() as session:
        session.add(WorkerRow(id=f"{host}:1:wrk_a", version="1", started_at=seen, seen_at=seen))
    assert is_alive(database_url) == alive


def test_no_database_is_no_life() -> None:
    assert not is_alive("postgresql+psycopg://nobody@127.0.0.1:1/none")
