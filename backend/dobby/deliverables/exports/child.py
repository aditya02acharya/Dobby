"""Makes one finished file and writes it to standard output, behind a line that says what it is.

Started by `making.py` through `core.limited`. The request is written by our own process, so it may
be unpickled. What comes from outside are the files in it, which only the writers here open.
"""

import json
import pickle
import sys
from typing import Any

from dobby.core.errors import DobbyError
from dobby.core.limited_child import begin

from .exporter import export
from .label import Label
from .stamped import stamped


def main() -> None:
    data = b""
    try:
        about, data = answer(*pickle.loads(begin().request))  # noqa: S301
    except MemoryError:
        raise
    except DobbyError as refusal:
        about = {"refused": refusal.code, "message": refusal.message}
    except Exception as error:  # noqa: BLE001 (parsers of damaged files raise anything)
        print(f"{type(error).__name__}: {error}", file=sys.stderr)  # noqa: T201
        about = {"refused": "damaged"}
    sys.stdout.buffer.write(json.dumps(about).encode() + b"\n")
    sys.stdout.buffer.write(data)


def answer(given: Any, wanted: str | Label) -> tuple[dict[str, Any], bytes]:
    """An `Original` in a format, or a PDF with a label."""
    if isinstance(wanted, Label):
        return {}, stamped(given, wanted)
    made = export(given, wanted)
    about = {"filename": made.filename, "media_type": made.media_type, "notes": made.notes}
    return about, made.data


if __name__ == "__main__":
    main()
