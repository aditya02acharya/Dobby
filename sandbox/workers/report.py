"""How a worker answers the service: `report.json` in the result directory."""

import json
import sys
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any

# What starting a program or a thread ends with when there are too many, also one of the browser's.
_NO_ROOM = ("Resource temporarily unavailable", "can't start new thread")


class Unusable(Exception):
    """It cannot be done. The message is shown to the agent and to people."""


class NotStarted(Exception):
    """A program that the worker needs did not start, which says nothing about the file."""


def answer(work: Callable[[dict[str, Any], Path], dict[str, Any]]) -> None:
    """Read the request from stdin, do the work and leave the report."""
    request = json.load(sys.stdin)
    out = Path(request["out"])
    try:
        report = work(request, out)
    except Unusable as problem:
        report = {"error": str(problem)}
    except NotStarted as problem:
        traceback.print_exc()
        report = {"error": str(problem), "not_started": True}
    except Exception as problem:
        traceback.print_exc()
        report = {"error": f"{type(problem).__name__}: {problem}"[:2000]}
        if any(sign in str(problem) for sign in _NO_ROOM):
            report = {"error": "The sandbox has too much to do at once.", "not_started": True}
    (out / "report.json").write_text(json.dumps(report), encoding="utf-8")
