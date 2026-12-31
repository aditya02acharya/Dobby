"""Reads one file and writes an `Extracted` as JSON to standard output.

Started by `extractor.py` through `core.limited`. The first line of the request says what is known
about the file. The rest is the file, unless the first line has its path.
"""

import json
import sys
from collections.abc import Callable
from pathlib import Path

from dobby.core.errors import Invalid
from dobby.core.limited_child import Task, begin

from .document import Extracted
from .hidden import with_secrets
from .kinds import Given, Kind, recognise
from .opaque import read_opaque

_NAMED = {
    Kind.PDF: "PDF",
    Kind.WORD: "Word document",
    Kind.WORKBOOK: "workbook",
    Kind.SLIDES: "presentation",
    Kind.HTML: "page",
    Kind.TABLE: "table",
    Kind.NOTEBOOK: "notebook",
    Kind.MAIL: "mail",
    Kind.DATABASE: "database",
    Kind.PROJECT: "zip",
}


def main() -> None:
    task = begin()
    given = given_by(task)
    read_text = read(given)
    if given.path:  # handed over by a person, and not a page from the web
        read_text = with_secrets(read_text, given)
    sys.stdout.buffer.write(read_text.model_dump_json().encode())


def given_by(task: Task) -> Given:
    about, _, data = task.request.partition(b"\n")
    known = json.loads(about)
    if path := known.pop("path", ""):
        return Given.stored(Path(path), known["name"], task.until)
    return Given(data, **known, until=task.until)


def read(given: Given) -> Extracted:
    kind = recognise(given)
    reader = _reader(kind)
    try:
        return reader(given) if reader else read_opaque(given, kind)
    except MemoryError:
        raise
    except Invalid as refusal:
        return Extracted.unreadable(refusal.message).model_copy(update={"refused": True})
    except Exception as error:  # noqa: BLE001 (parsers of damaged files raise anything)
        named = _NAMED.get(kind, "file")
        print(f"{kind}: {type(error).__name__}: {error}", file=sys.stderr)  # noqa: T201
        return Extracted.unreadable(f"This {named} is damaged and could not be read.")


def _reader(kind: Kind) -> Callable[[Given], Extracted] | None:  # noqa: C901 (one line a kind)
    """Loads only the one parser that is needed, which is most of the time a small file takes."""
    match kind:
        case Kind.PDF:
            from .pdf import read_pdf as reader
        case Kind.WORD:
            from .word import read_word as reader
        case Kind.WORKBOOK:
            from .workbook import read_workbook as reader
        case Kind.SLIDES:
            from .slides import read_slides as reader
        case Kind.HTML:
            from .html import read_html as reader
        case Kind.MARKDOWN:
            from .plain import read_markdown as reader
        case Kind.TABLE:
            from .table import read_table as reader
        case Kind.NOTEBOOK:
            from .notebook import read_notebook as reader
        case Kind.MAIL:
            from .mail import read_mail as reader
        case Kind.DATABASE:
            from .database import read_database as reader
        case Kind.PROJECT:
            from .project import read_project as reader
        case Kind.TEXT:
            from .plain import read_text as reader
        case _:
            return None
    return reader


if __name__ == "__main__":
    main()
