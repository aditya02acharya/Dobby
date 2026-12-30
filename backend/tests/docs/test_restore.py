"""The backup and restore commands of OPERATIONS.md, as written there, against a real database."""

import re
import shlex
import subprocess
import time
from collections.abc import Generator
from pathlib import Path

import pytest

from tests.support.postgres import IMAGE

PAGE = Path(__file__).parents[3] / "docs" / "OPERATIONS.md"
_FOR_THE_DATABASE = re.compile(
    r"^docker compose exec -T db (pg_(?:dump|restore) [^<>\n]+)", re.MULTILINE
)


@pytest.fixture
def server() -> Generator[str]:
    """A container set up as compose.yaml does it. Its name."""
    name = _docker(
        "run", "--detach", "--rm", "--label", "dobby-test", "--tmpfs", "/var/lib/postgresql",
        "--env", "POSTGRES_USER=dobby", "--env", "POSTGRES_PASSWORD=dobby",
        "--env", "POSTGRES_DB=dobby", IMAGE,
    ).decode().strip()  # fmt: skip
    try:
        _wait_until_ready(name)
        yield name
    finally:
        _docker("rm", "--force", "--volumes", name)


def test_a_restore_leaves_nothing_of_what_came_after_the_backup(server: str) -> None:
    """Going back after an upgrade: the newer version has added a job, and a table that refers to
    the old ones."""
    dump, restore = _FOR_THE_DATABASE.findall(PAGE.read_text(encoding="utf-8"))
    _sql(server, "CREATE TABLE jobs (id text PRIMARY KEY); INSERT INTO jobs VALUES ('old')")
    backup = _docker("exec", "-i", server, *shlex.split(dump))
    _sql(server, "INSERT INTO jobs VALUES ('new')")
    _sql(server, "CREATE TABLE later (job_id text REFERENCES jobs)")

    _docker("exec", "-i", server, *shlex.split(restore), given=backup)

    assert _sql(server, "SELECT id FROM jobs") == "old"
    assert _sql(server, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'") == "jobs"


def _sql(server: str, statement: str) -> str:
    command = ("psql", "-U", "dobby", "-d", "dobby", "-v", "ON_ERROR_STOP=1", "-tAc", statement)
    return _docker("exec", server, *command).decode().strip()


def _docker(*arguments: str, given: bytes = b"") -> bytes:
    result = subprocess.run(["docker", *arguments], input=given, capture_output=True, check=False)
    assert result.returncode == 0, result.stderr.decode()
    return result.stdout


def _wait_until_ready(server: str) -> None:
    ready = ["docker", "exec", server, "pg_isready", "-h", "127.0.0.1", "-U", "dobby"]
    deadline = time.monotonic() + 60
    while subprocess.run(ready, capture_output=True, check=False).returncode != 0:
        assert time.monotonic() < deadline, "the database did not start"
        time.sleep(0.2)
