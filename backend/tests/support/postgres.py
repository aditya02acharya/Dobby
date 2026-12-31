"""A Postgres server for a test run, and a fresh database for each test."""

import os
import secrets
import subprocess
import time
from collections.abc import Generator
from contextlib import contextmanager

import psycopg
from psycopg import sql
from sqlalchemy.engine import make_url

IMAGE = "postgres:19-alpine"
LONGEST_RUN = "14400"  # seconds; then a container ends, also when its test run was killed
_FAST = ["-c", "fsync=off", "-c", "synchronous_commit=off", "-c", "full_page_writes=off"]


@contextmanager
def server() -> Generator[str]:
    """The URL of a server whose user may create databases.

    Uses `DOBBY_TEST_DATABASE_URL` when it is set, and otherwise a container of its own.
    """
    if given := os.environ.get("DOBBY_TEST_DATABASE_URL"):
        yield given
        return
    password = secrets.token_hex(8)
    container = _docker(
        "run", "--detach", "--rm", "--label", "dobby-test", "--publish", "127.0.0.1::5432",
        "--env", f"POSTGRES_PASSWORD={password}", "--tmpfs", "/var/lib/postgresql",
        "--entrypoint", "timeout", IMAGE,
        LONGEST_RUN, "docker-entrypoint.sh", "postgres", *_FAST,
    )  # fmt: skip
    try:
        address = _docker("port", container, "5432/tcp").splitlines()[0]
        url = f"postgresql://postgres:{password}@{address}/postgres"
        _wait_until_ready(url)
        yield url
    finally:
        _docker("rm", "--force", "--volumes", container)


def create_database(server_url: str, name: str, *, template: str | None = None) -> str:
    """Create a database, as a copy of another when `template` is given, and return its URL."""
    statement = sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name))
    if template:
        statement += sql.SQL(" TEMPLATE {}").format(sql.Identifier(template))
    with psycopg.connect(server_url, autocommit=True) as connection:
        connection.execute(statement)
    return make_url(server_url).set(database=name).render_as_string(hide_password=False)


def drop_database(server_url: str, name: str) -> None:
    with psycopg.connect(server_url, autocommit=True) as connection:
        connection.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
        )


def _docker(*arguments: str) -> str:
    result = subprocess.run(["docker", *arguments], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(
            f"docker {arguments[0]} failed: {result.stderr.strip()}\nStart Docker, or point "
            "DOBBY_TEST_DATABASE_URL at a Postgres 19 server where databases may be created."
        )
    return result.stdout.strip()


def _wait_until_ready(url: str) -> None:
    deadline = time.monotonic() + 60
    while True:
        try:
            # Over TCP: the image's temporary first server answers on its Unix socket only.
            with psycopg.connect(url, connect_timeout=2):
                return
        except psycopg.OperationalError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.1)
