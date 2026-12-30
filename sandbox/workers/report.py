"""How a worker answers the service: `report.json` in the result directory."""

import json
import sys
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any


class Unusable(Exception):
    """The input cannot be processed. The message is shown to the agent and to people."""


def answer(work: Callable[[dict[str, Any], Path], dict[str, Any]]) -> None:
    """Read the request from stdin, do the work and leave the report."""
    request = json.load(sys.stdin)
    out = Path(request["out"])
    try:
        report = work(request, out)
    except Unusable as problem:
        report = {"error": str(problem)}
    except Exception as problem:
        traceback.print_exc()
        report = {"error": f"{type(problem).__name__}: {problem}"[:2000]}
    (out / "report.json").write_text(json.dumps(report), encoding="utf-8")
