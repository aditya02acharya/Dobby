"""Reads the look of one file, or its words, and writes that as JSON to standard output.

Started by `service.py` through `core.limited`, because the file comes from outside. The request is
"look" or "words", and in a second line the path of the file.
"""

import base64
import json
import sys
from dataclasses import asdict
from pathlib import Path

from dobby.core.errors import Invalid
from dobby.core.limited_child import begin
from dobby.deliverables.exports.packages import read_package, read_xml

from .names import P, W
from .parts import main_part
from .slides import read_slides
from .word import read_word
from .words import Words, words_apart_from_look

_READERS = {
    f"{{{P}}}presentation": (read_slides, "base.pptx"),
    f"{{{W}}}document": (read_word, "base.docx"),
}
_DAMAGED = "The look could not be read: the file is damaged."
_LOCKED = "The look could not be read: the file has a password, or it is in the format before 2007."
_OLD_OFFICE = b"\xd0\xcf\x11\xe0"  # which is also what a file with a password is wrapped in


def main() -> None:
    try:
        wanted, _, path = begin().request.decode().partition("\n")
        data = Path(path).read_bytes()
        answer = read(data) if wanted == "look" else asdict(words_in(data))
    except MemoryError:
        raise
    except Invalid as refusal:
        answer = {"problem": refusal.message}
    except Exception as error:  # noqa: BLE001 (parsers of damaged files raise anything)
        print(f"{type(error).__name__}: {error}", file=sys.stderr)  # noqa: T201
        answer = {"problem": _DAMAGED}
    sys.stdout.write(json.dumps(answer))


def words_in(data: bytes) -> Words:
    return words_apart_from_look(read_package(data))


def read(data: bytes) -> dict[str, object]:
    if data.startswith(_OLD_OFFICE):
        raise Invalid(_LOCKED)
    files = read_package(data)
    known = _READERS.get(read_xml(files[main_part(files)]).tag)
    if known is None:
        raise Invalid(
            "The look could not be read. Dobby can take a look from PowerPoint and Word files."
        )
    reader, name = known
    look, base = reader(files)
    return {
        "look": look.model_dump(mode="json"),
        "base": base64.b64encode(base).decode(),
        "name": name,
    }


if __name__ == "__main__":
    main()
