"""How Chromium is started, with a stand-in for it: the real one fails only now and then."""

import json
import sys
from collections.abc import Generator
from importlib import import_module
from io import StringIO
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from playwright.sync_api import Error as BrowserError

from dobby_sandbox.errors import NotStarted
from dobby_sandbox.inspection import _read_report
from dobby_sandbox.settings import Settings
from dobby_sandbox.workspace import Workspaces

WORKERS = Path(__file__).parents[2] / "workers"
_CRASHED = BrowserError("Target page, context or browser has been closed\nBrowser logs: ...")


@pytest.fixture
def workers(monkeypatch: pytest.MonkeyPatch) -> Generator[tuple[Any, Any, Any]]:
    """The two modules, and the browser type they start."""
    monkeypatch.syspath_prepend(str(WORKERS))
    offline, report = import_module("offline"), import_module("report")
    started = MagicMock()
    monkeypatch.setattr(offline, "sync_playwright", started)
    yield offline, report, started.return_value.__enter__.return_value.chromium
    for name in ("offline", "report"):
        sys.modules.pop(name, None)


def test_a_browser_that_crashes_as_it_starts_is_started_once_more(workers: Any) -> None:
    offline, _, chromium = workers
    browser = MagicMock()
    without_pages = MagicMock()
    without_pages.new_page.side_effect = _CRASHED
    chromium.launch.side_effect = [without_pages, browser]
    with offline.chromium() as started:
        assert started is browser


def test_a_page_that_crashes_before_it_shows_anything_is_no_fault_of_the_file(workers: Any) -> None:
    offline, report, _ = workers
    context = MagicMock()
    context.new_page.side_effect = BrowserError("BrowserContext.new_page: Target crashed")
    with pytest.raises(report.NotStarted):
        offline.new_page(context)


_NO_ROOM = "Error: Cannot launch Node.js executable: [Errno 11] Resource temporarily unavailable"


@pytest.mark.parametrize(
    "error", [_CRASHED, RuntimeError("can't start new thread"), RuntimeError(_NO_ROOM)]
)
def test_a_browser_that_does_not_start_is_no_fault_of_the_page(
    workers: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, error: Exception
) -> None:
    offline, report, chromium = workers
    chromium.launch.side_effect = error

    def work(request: dict[str, Any], out: Path) -> dict[str, Any]:
        with offline.chromium():
            return {}

    spaces = Workspaces(Settings(token="t", workspaces=tmp_path, min_free_bytes=0))
    spaces.prepare()
    workspace = spaces.open("job")
    result = workspace.new_result()
    out = workspace.results.root / result
    monkeypatch.setattr(sys, "stdin", StringIO(json.dumps({"out": str(out)})))
    report.answer(work)
    with pytest.raises(NotStarted) as stopped:
        _read_report(workspace, result, "")
    assert stopped.value.status == 503
    assert stopped.value.message in (
        "The browser of the sandbox did not start. The machine may be too busy or short of memory.",
        "The sandbox has too much to do at once.",
    )
