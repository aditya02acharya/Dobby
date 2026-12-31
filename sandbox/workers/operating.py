"""Tries every control of a page as a person would, by mouse or by keyboard.

It says what each one did, not whether that was right. A control that did nothing is tried again on
a fresh page, because "Check" does nothing before an answer and "Start again" nothing at the start.
What the page does by itself, such as a clock or a drawing that moves, is not put down to a control.
"""

import os
import signal
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from pathlib import Path
from threading import Timer
from typing import Any, Literal, Protocol

from playwright.sync_api import Error as BrowserError
from playwright.sync_api import Frame, Page

WATCH = (Path(__file__).parent / "operating.js").read_text(encoding="utf-8")

_ROUNDS = 3
_MOST = 60  # controls of one page
_SECONDS = 25.0  # for one page, one way
_CLICK_MS = 1_200
_STUCK_S = 15.0  # a control that keeps the page busy for this long will not let go of it
_WAITS_MS = (20, 80, 200, 400)  # for something to happen
_TYPED = {
    "email": "ann@example.org",
    "url": "https://example.org",
    "tel": "0123456",
    "date": "2026-05-04",
    "month": "2026-05",
    "week": "2026-W19",
    "time": "10:30",
    "datetime-local": "2026-05-04T10:30",
    "color": "#336699",
}
_CHOSEN = ("checkbox", "radio", "switch")
_PRESSED = ("button", "submit", "reset", "image")

_SHOW = "e => e.scrollIntoView({block: 'center', behavior: 'instant'})"

type By = Literal["mouse", "keyboard"]


class OpenPage(Protocol):
    """What this needs of the page it tries."""

    page: Page
    touch: bool  # there is a finger instead of a mouse
    notes: list[dict[str, str]]  # console messages and uncaught errors, as they come

    @property
    def frame(self) -> Frame: ...
    def open(self) -> None: ...
    def leads_nowhere(self, address: str) -> bool: ...


@dataclass
class Tried:
    controls: list[dict[str, Any]] = field(default_factory=list)
    left: list[str] = field(default_factory=list)  # names of those that never could be used
    untried: list[str] = field(default_factory=list)  # and of those whose turn never came
    stuck: bool = False  # one of them stopped the page for good


def operate(view: OpenPage, by: By) -> Tried:
    """Leaves the page in whatever state the last control brought it to."""
    return _Trying(view, by).all()


class _Trying:
    def __init__(self, view: OpenPage, by: By) -> None:
        self._view, self._by = view, by
        self._ends = time.monotonic() + _SECONDS
        self._done: dict[tuple[str, str], dict[str, Any]] = {}
        self._waiting: dict[tuple[str, str], None] = {}  # seen, and not used yet
        self._stuck = False

    def all(self) -> Tried:
        for turn in range(_ROUNDS):
            self._view.page.wait_for_timeout(_WAITS_MS[1])  # for a late error of the last control
            self._view.open()
            self._round(backwards=turn % 2 == 1)
            settled = all(each["changed"] or each["error"] for each in self._done.values())
            if self._late or self._stuck or (settled and not self._waiting):
                break
        names = list(dict.fromkeys(name for _, name in self._waiting))[:20]
        done = list(self._done.values())
        if self._late or self._stuck:  # nobody knows whether they could have been used
            return Tried(done, untried=names, stuck=self._stuck)
        return Tried(done, left=names)

    @property
    def _late(self) -> bool:
        return time.monotonic() > self._ends or len(self._done) >= _MOST

    def _round(self, backwards: bool) -> None:
        """Every control once, also those that only appear because of another."""
        now: set[object] = set()  # elements by number, and controls by place and name
        while not self._late and not self._stuck:
            control = self._next(now, backwards)
            if control is None:
                return
            key = control["selector"], control["name"]
            now |= {key, control["number"]}
            with self._watched():
                error, changed = self._try(control)
            if self._stuck:
                error, changed = "The page stopped answering.", True
            if error is None:
                continue
            self._waiting.pop(key, None)
            self._done[key] = {
                "name": control["name"],
                "selector": control["selector"],
                "by": self._by,
                "error": error[:500],
                "changed": changed,
            }

    @contextmanager
    def _watched(self) -> Generator[None]:
        """Ends the page when a control keeps it busy for ever. Nothing else would return then."""

        def end() -> None:
            self._stuck = True
            _end_pages()

        timer = Timer(_STUCK_S, end)
        timer.start()
        try:
            yield
        except BrowserError:
            if not self._stuck:
                raise
        finally:
            timer.cancel()

    def _next(self, now: set[object], backwards: bool) -> dict[str, Any] | None:
        found = self._view.frame.evaluate("window.__trying.controls()")
        possible = []
        for control in reversed(found) if backwards else found:
            key = control["selector"], control["name"]
            if key in now or control["number"] in now or control["type"] in ("file", "color"):
                continue
            if not control["here"] and not self._view.leads_nowhere(control["href"]):
                continue  # another place says nothing about this page
            before = self._done.get(key)
            if before and (before["changed"] or before["error"]):
                continue
            if before is None:
                self._waiting.setdefault(key)
            if control["usable"]:
                possible.append(control)
        return possible[0] if possible else None

    def _try(self, control: dict[str, Any]) -> tuple[str | None, bool]:
        """What went wrong and whether anything changed. None: it could not be used just now."""
        view = self._view
        if not control["here"]:
            return f"It leads to {control['href']}, which is not there.", False
        # The browser scrolls to what is used, which is not something that the control did.
        view.frame.locator(control["press"] or control["selector"]).first.evaluate(_SHOW)
        self._watch_alone()
        noted = len(view.notes)
        try:
            act = _by_mouse if self._by == "mouse" else _by_keyboard
            act(view, control, self._changed)
        except _OutOfReachError as error:
            return str(error), False
        except BrowserError as error:
            if self._changed():  # it went away while it was being used
                return self._wrong(noted), True
            covered = "intercepts pointer events" in error.message or "Timeout" in error.message
            return (None if covered else error.message.splitlines()[0]), False
        changed = False
        for wait in _WAITS_MS:
            view.page.wait_for_timeout(wait)
            changed = self._changed()
            if changed or len(view.notes) > noted:
                break
        return self._wrong(noted), changed

    def _wrong(self, since: int) -> str:
        """Only what no page means to do: an uncaught error, or something the policy stopped."""
        for note in self._view.notes[since:]:
            if note["level"] == "exception" or "Content Security Policy" in note["text"]:
                return note["text"]
        return ""

    def _watch_alone(self) -> None:
        """Take note of how the page is, and of what in it moves although nobody touches it."""
        frame = self._view.frame
        frame.evaluate("window.__trying.mark()")
        if pause := frame.evaluate("window.__trying.unrest()"):
            self._view.page.wait_for_timeout(pause)
            frame.evaluate("window.__trying.leaveOut(); window.__trying.mark()")

    def _changed(self) -> bool:
        for _ in range(3):
            if self._stuck:
                break
            try:
                return self._view.frame.evaluate("window.__trying.changed()")
            except BrowserError:  # the page is loading again
                self._view.page.wait_for_timeout(200)
        return True


def _end_pages() -> None:
    """Chromium shows each page in a process of its own, below this one."""
    below, pages = {os.getpid()}, []
    found = []
    for folder in Path("/proc").glob("[0-9]*"):
        try:
            parent = int((folder / "stat").read_text().rpartition(")")[2].split()[1])
            found.append((int(folder.name), parent, (folder / "cmdline").read_text()))
        except OSError:
            continue  # it has ended
    while new := [each for each in found if each[1] in below and each[0] not in below]:
        below |= {number for number, _, _ in new}
        pages += [number for number, _, command in new if "--type=renderer" in command]
    for number in pages:
        with suppress(ProcessLookupError):
            os.kill(number, signal.SIGKILL)


class _OutOfReachError(Exception):
    pass


def _by_mouse(view: OpenPage, control: dict[str, Any], _changed: Callable[[], bool]) -> None:
    element = view.frame.locator(control["press"] or control["selector"]).first
    press = element.tap if view.touch else element.click
    if control["tag"] == "select":
        chosen = element.evaluate("e => e.selectedIndex")
        count = element.evaluate("e => e.options.length")
        if count > 1:
            element.select_option(index=(chosen + 1) % count, timeout=_CLICK_MS)
        return
    if control["type"] == "range":
        box = element.bounding_box()
        if box:
            share = 0.8 if element.evaluate("e => e.value <= (+e.min + +e.max) / 2") else 0.2
            place = {"x": box["width"] * share, "y": box["height"] / 2}
            press(position=place, timeout=_CLICK_MS)  # ty: ignore[invalid-argument-type]
        return
    press(timeout=_CLICK_MS)
    if _takes_words(control):
        element.fill(_words_for(view.frame, control), timeout=_CLICK_MS)


def _by_keyboard(view: OpenPage, control: dict[str, Any], changed: Callable[[], bool]) -> None:
    frame = view.frame
    element = frame.locator(control["selector"]).first
    if not element.evaluate("e => (e.focus(), e.contains(document.activeElement))"):
        raise _OutOfReachError("The keyboard cannot reach it.")
    if _takes_words(control):
        if control["type"] in _TYPED:
            element.fill(_words_for(frame, control), timeout=_CLICK_MS)
        else:
            element.press("ControlOrMeta+a")
            element.press_sequentially(_words_for(frame, control), timeout=_CLICK_MS)
        return
    for key in _keys_for(control):
        element.press(key, timeout=_CLICK_MS)
        frame.page.wait_for_timeout(_WAITS_MS[0])
        if changed():
            return


def _keys_for(control: dict[str, Any]) -> tuple[str, ...]:
    if control["tag"] == "select":
        return ("ArrowDown", "ArrowUp")
    if control["type"] in ("range", "slider", "spinbutton"):
        return ("ArrowRight", "ArrowLeft", "ArrowUp")
    if control["type"] in _CHOSEN:
        return ("Space",)
    if control["type"] == "tab":
        return ("Enter", "Space", "ArrowRight")
    return ("Enter", "Space")


def _takes_words(control: dict[str, Any]) -> bool:
    if control["tag"] in ("textarea",) or control["editable"]:
        return True
    return control["tag"] == "input" and control["type"] not in (*_CHOSEN, *_PRESSED, "range")


def _words_for(frame: Frame, control: dict[str, Any]) -> str:
    if control["type"] != "number":
        return _TYPED.get(control["type"], "test")
    element = frame.locator(control["selector"]).first
    low, high, now = element.evaluate("e => [e.min, e.max, e.value]")
    for candidate in ("3", low, high):
        fits = (not low or float(candidate) >= float(low)) and (
            not high or float(candidate) <= float(high)
        )
        if candidate and candidate != now and fits:
            return candidate
    return now or "3"
