"""Alembic's entry point.

`dobby.store.migrate` passes an open connection. The `alembic` command does not, so it connects to
`DOBBY_DATABASE_URL`.
"""

from typing import Any, Literal

from alembic import context
from alembic.autogenerate.api import AutogenContext
from sqlalchemy import Connection, Enum, NullPool, create_engine
from sqlalchemy.engine import make_url

from dobby.core.config import Settings
from dobby.store.tables import Base
from dobby.store.tables.base import CleanJson, CleanText, VerbatimJson


def render_item(kind: str, item: Any, autogen: AutogenContext) -> str | Literal[False]:
    """Write our own column types as plain Postgres types: a migration must not import our code."""
    if kind != "type":
        return False
    match item:
        case CleanText():
            return "sa.Text()"
        case VerbatimJson():
            autogen.imports.add("from sqlalchemy.dialects import postgresql")
            return "postgresql.JSON()"
        case CleanJson():
            autogen.imports.add("from sqlalchemy.dialects import postgresql")
            return "postgresql.JSONB()"
        case Enum():  # no constraint, so a new member needs no migration
            return f"sa.String({item.length})"
    return False


def run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata, render_item=render_item)
    with context.begin_transaction():
        context.run_migrations()


given: Connection | None = context.config.attributes.get("connection")
if given is not None:
    run(given)
else:
    url = make_url(Settings().database_url.get_secret_value())
    engine = create_engine(url.set(drivername="postgresql+psycopg"), poolclass=NullPool)
    with engine.begin() as own:
        run(own)
