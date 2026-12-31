"""SQLite files: which tables they hold. Programs in the sandbox ask them for what is inside."""

import sqlite3
from collections.abc import Generator
from contextlib import contextmanager

from dobby.contract import Receipt

from .document import Extracted, lacking
from .kinds import Given
from .words import count
from .writer import Writer, tidy

_MOST_TABLES = 500
_MODES = slice(18, 20)  # bytes of the header that say whether changes are kept in a second file
_STEPS = 100_000  # of the engine between two looks at the time


def read_database(given: Given) -> Extracted:
    writer = Writer(given.until)
    rows = 0
    unknown = 0
    with opened(given, writer) as database:
        tables = tables_of(database)
        for table in tables:
            number = _count(database, table)
            rows += number or 0
            unknown += number is None
            writer.section(f"table {table}")
            size = count(number, "row") if number is not None else "rows not counted"
            writer.line(f"## Table {tidy(table)}, {size}")
            for _, name, kind, required, _, key in database.execute(
                f"PRAGMA table_info({quoted(table)})"
            ):
                notes = [tidy(kind), "key" if key else "", "required" if required else ""]
                writer.line(f"- {tidy(name)}: {', '.join(filter(None, notes)) or 'any'}")
            writer.line("")
    if not tables:
        return Extracted.unreadable("This database has no tables.")
    what = f"SQLite database, {count(len(tables), 'table')}"
    return Extracted(
        text=writer.text,
        outline=writer.sections,
        receipt=Receipt(
            what=f"{what}, {count(rows, 'row')}" if not unknown else what,
            unit="table",
            total=len(tables),
            missing=lacking(
                f"The rows of {count(unknown, 'table')} could not be counted." if unknown else ""
            ),
        ),
    )


@contextmanager
def opened(given: Given, writer: Writer) -> Generator[sqlite3.Connection]:
    """A copy in memory, so that nothing can be written and no second file is looked for."""
    with given.open() as file:
        data = file.read()
    data = data[: _MODES.start] + b"\x01\x01" + data[_MODES.stop :]
    database = sqlite3.connect(":memory:")
    database.deserialize(data)
    # What stands in the file must not run functions, nor lead the engine astray.
    for rule in ("trusted_schema = OFF", "cell_size_check = ON", "query_only = ON"):
        database.execute(f"PRAGMA {rule}")
    database.set_progress_handler(lambda: writer.is_late, _STEPS)
    try:
        yield database
    finally:
        database.close()


def tables_of(database: sqlite3.Connection) -> list[str]:
    found = database.execute(
        "SELECT name FROM sqlite_schema WHERE type = 'table' AND name NOT LIKE 'sqlite\\_%' "
        "ESCAPE '\\' ORDER BY rowid LIMIT ?",
        (_MOST_TABLES,),
    )
    return [name for (name,) in found]


def quoted(name: str) -> str:
    return '"{}"'.format(name.replace('"', '""'))


def _count(database: sqlite3.Connection, table: str) -> int | None:
    """None when it takes too long, or when the table needs an extension that is not here."""
    try:
        [(number,)] = database.execute(f"SELECT count(*) FROM {quoted(table)}")  # noqa: S608
    except sqlite3.OperationalError:
        return None
    return number
