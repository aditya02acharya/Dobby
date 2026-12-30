"""Reads one file from standard input and writes an `Extracted` as JSON to standard output.

Started by `extractor.py` through `core.limited`. The first line of the request says what is known
about the file; the rest is the file.
"""

import json
import sys
from collections.abc import Callable

from dobby.core.limited_child import begin

from .document import Extracted
from .kinds import Given, Kind, recognise

_WITHOUT_TEXT = {
    Kind.IMAGE: "This is a picture. It has no text to quote; a model that sees pictures can "
    "describe it.",
    Kind.OTHER_DOCUMENT: "This document is old, password-protected or in a format that is not read "
    "here. Save it as PDF, .docx, .xlsx or .pptx without a password and add that.",
    Kind.ARCHIVE: "This is an archive. Unpack it and add the files that matter.",
    Kind.MEDIA: "This is sound or video, which cannot be read as text. Add a transcript.",
    Kind.BINARY: "This kind of file has no text that can be read.",
}


def main() -> None:
    task = begin()
    about, _, data = task.request.partition(b"\n")
    given = Given(data, **json.loads(about), until=task.until)
    sys.stdout.buffer.write(read(given).model_dump_json().encode())


def read(given: Given) -> Extracted:
    kind = recognise(given)
    if note := _WITHOUT_TEXT.get(kind):
        return Extracted.unreadable(note)
    reader = _reader(kind)
    try:
        return reader(given)
    except MemoryError:
        raise
    except Exception as error:  # noqa: BLE001 (parsers of damaged files raise anything)
        print(f"{kind}: {type(error).__name__}: {error}", file=sys.stderr)  # noqa: T201
        return Extracted.unreadable(f"This {kind} file is damaged and could not be read.")


def _reader(kind: Kind) -> Callable[[Given], Extracted]:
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
            from .plain import read_table as reader
        case _:
            from .plain import read_text as reader
    return reader


if __name__ == "__main__":
    main()
