"""Shows the beginning of a stored file. Started by `extractor.py`, like `child`.

What a person sees is what is in the file. Where Dobby reads a file as text, such as a PDF, `text`
stays empty here, and whoever asked fills it in from the text that is stored.
"""

import csv
import io
import sys
from collections.abc import Callable, Iterable
from itertools import islice

from dobby.contract import Peek, SheetPreview
from dobby.core.errors import Invalid
from dobby.core.limited_child import begin
from dobby.sources.languages import format_of
from dobby.sources.projects import open_project

from .child import given_by
from .kinds import Given, Kind, recognise
from .plain import decode
from .table import separator_of
from .words import beginning
from .writer import Writer

_ROWS = 5
_COLUMNS = 50
_SHEETS = 20
_MEMBERS = 500
_LONGEST_CELL = 200
_FOR_BROWSERS = (b"\x89PNG", b"\xff\xd8\xff", b"GIF8", b"BM")


def main() -> None:
    given = given_by(begin())
    kind = recognise(given)
    show = _SHOWN.get(kind)
    try:
        peek = show(given) if show else Peek(kind=_NAMES.get(kind, "nothing"))
    except MemoryError:
        raise
    except Exception:  # noqa: BLE001 (the row says already that it could not be read)
        peek = Peek(kind="nothing")
    sys.stdout.buffer.write(peek.model_dump_json().encode())


def _text(given: Given) -> Peek:
    is_code = bool(format_of(given.name)) and recognise(given) != Kind.MARKDOWN
    text, more = beginning(decode(given))
    return Peek(kind="code" if is_code else "text", text=text, more=more)


def _picture(given: Given) -> Peek:
    """Only of a kind that a browser shows."""
    is_shown = given.data.startswith(_FOR_BROWSERS) or given.data[8:12] in (b"WEBP", b"avif")
    return Peek(kind="picture" if is_shown else "nothing")


def _table(given: Given) -> Peek:
    text = decode(given)[:1_000_000]
    rows = csv.reader(io.StringIO(text), delimiter=separator_of(given.name, text))
    return Peek(kind="table", sheets=[_sheet(given.name, rows)])


def _workbook(given: Given) -> Peek:
    from .workbook import open_workbook

    sheets = []
    with given.open() as file, given.open() as again:
        values, formulas = open_workbook(file, results=True), open_workbook(again, results=False)
        for name in values.sheetnames[:_SHEETS]:
            if not hasattr(values[name], "iter_rows"):  # a chart
                continue
            rows = values[name].iter_rows(max_row=_ROWS + 1, values_only=True)
            found = {}
            for cells in formulas[name].iter_rows(max_row=_ROWS, max_col=_COLUMNS):
                for cell in cells:
                    if isinstance(cell.value, str) and cell.value.startswith("="):
                        found[cell.coordinate] = cell.value[:_LONGEST_CELL]
            sheets.append(_sheet(name, rows).model_copy(update={"formulas": found}))
        more = len(values.sheetnames) - len(sheets)
    return Peek(kind="table", sheets=sheets, more=more)


def _database(given: Given) -> Peek:
    from .database import opened, quoted, tables_of

    sheets = []
    with opened(given, Writer(given.until)) as database:
        tables = tables_of(database)
        for table in tables[:_SHEETS]:
            rows = database.execute(f"SELECT * FROM {quoted(table)} LIMIT {_ROWS}")  # noqa: S608
            names = tuple(column[0] for column in rows.description)
            sheets.append(_sheet(table, [names, *rows]))
    return Peek(kind="table", sheets=sheets, more=len(tables) - len(sheets))


def _project(given: Given) -> Peek:
    try:
        with given.open() as file:
            members = open_project(file).members
    except Invalid:
        return Peek(kind="nothing")
    # First what lies at the top, as it is read there.
    ordered = sorted(members, key=lambda member: ("/" in member.path, member.path))
    return Peek(kind="project", members=ordered[:_MEMBERS], more=max(0, len(members) - _MEMBERS))


def _sheet(name: str, rows: Iterable[Iterable[object]]) -> SheetPreview:
    """`rows` may have one more than is shown, which tells that there is more."""
    taken = [list(row) for row in islice(rows, _ROWS + 1)]
    return SheetPreview(
        name=name,
        rows=[[_cell(value) for value in row[:_COLUMNS]] for row in taken[:_ROWS]],
        truncated=len(taken) > _ROWS or any(len(row) > _COLUMNS for row in taken),
    )


def _cell(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        return f"{len(value):,} bytes"
    return str(value)[:_LONGEST_CELL]


_NAMES = {
    Kind.PDF: "pages",
    Kind.SLIDES: "pages",
    Kind.WORD: "text",
    Kind.NOTEBOOK: "text",
    Kind.MAIL: "text",
}
_SHOWN: dict[Kind, Callable[[Given], Peek]] = {
    Kind.TEXT: _text,
    Kind.MARKDOWN: _text,
    Kind.HTML: _text,
    Kind.IMAGE: _picture,
    Kind.TABLE: _table,
    Kind.WORKBOOK: _workbook,
    Kind.DATABASE: _database,
    Kind.PROJECT: _project,
}

if __name__ == "__main__":
    main()
