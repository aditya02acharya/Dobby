"""Reads one file from standard input and writes an `Extracted` as JSON to standard output.

Runs as `python -I -m dobby.sources.extraction.child`, started by `extractor.py`. The first line of
input holds the settings; the rest is the file.
"""

import json
import resource
import sys
from collections.abc import Callable

from .document import Extracted
from .kinds import Given, Kind, recognise

_READING_SHARE = 0.75  # of the time allowed, after which a reader hands in what it has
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
    settings = json.loads(sys.stdin.buffer.readline())
    _limit(settings["memory_bytes"], settings["seconds"])
    until = settings["seconds"] * _READING_SHARE
    given = Given(sys.stdin.buffer.read(), **settings["given"], until=until)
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


def _limit(memory_bytes: int, seconds: int) -> None:
    limits = {
        resource.RLIMIT_AS: memory_bytes,
        resource.RLIMIT_CPU: seconds,
        resource.RLIMIT_FSIZE: 0,  # it has no business writing files
        resource.RLIMIT_CORE: 0,
        resource.RLIMIT_NOFILE: 128,
    }
    for limit, value in limits.items():
        try:
            resource.setrlimit(limit, (value, value))
        except ValueError, OSError:  # macOS refuses some of them; the image is Linux
            continue


if __name__ == "__main__":
    main()
