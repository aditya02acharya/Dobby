"""Leaves a page open for a while: one that shows the time has to go on with it."""

import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from playwright.sync_api import Browser, Page

_MINUTES = 20
_LONGEST = 80  # letters of a line that is quoted
A_MOMENT_MS = 100  # until a script that leaves the page is heard of
# A page that shuffles would else show other words each time, and not because of the clock.
_NO_CHANCE = """(() => { let last = 1;
  Math.random = () => (last = last * 16807 % 2147483647) / 2147483647;
  crypto.getRandomValues = (into) => into.fill(Math.random() * 2 ** 31);
  crypto.randomUUID = () => `${Math.random()}`; })()"""
_THE_MOMENT = re.compile(r"\b10\D{1,3}[02][01](\D[0-5]\d)?\b")  # as a clock shows it, in `_lines`


def standing_still(
    browser: Browser, path: Path, in_the_page: str, watch: Callable[[Page], None]
) -> str:
    """The first line that says something else to whoever opens the page 20 minutes later, and still
    stands there for whoever left it open. Empty if there is none. `watch` gets each page before it
    is opened."""
    # In the morning, so that what is over at the end of a day has not begun.
    now = datetime.now().replace(hour=10, minute=0, second=0, microsecond=0)
    for fill in (False, True):
        before, after = _lines(browser, path, in_the_page, watch, now, fill=fill, stay=True)
        later, _ = _lines(browser, path, in_the_page, watch, now, fill=fill, minutes=_MINUTES)
        if fill:  # what was filled in may have its moment noted beside it
            later = [_THE_MOMENT.sub("", line) for line in later]
        for line in before:
            if line in after and (_THE_MOMENT.sub("", line) if fill else line) not in later:
                return line[:_LONGEST]
    return ""


def _lines(
    browser: Browser,
    path: Path,
    in_the_page: str,
    watch: Callable[[Page], None],
    now: datetime,
    *,
    fill: bool,
    minutes: int = 0,
    stay: bool = False,
) -> tuple[list[str], list[str]]:
    page = browser.new_page(viewport={"width": 390, "height": 844})
    watch(page)
    page.add_init_script(_NO_CHANCE)
    page.clock.install(time=now.replace(minute=minutes))
    page.goto(path.resolve().as_uri())
    page.clock.pause_at(now.replace(minute=minutes + 1))  # else the seconds would go on
    page.evaluate(in_the_page)
    if fill:
        page.evaluate("dobbyCheck.fillInForClock()")
    before = _read(page)
    if stay:
        page.clock.fast_forward(_MINUTES * 60_000)
        page.wait_for_timeout(A_MOMENT_MS)
    after = _read(page)
    page.close()
    return before, after


def _read(page: Page) -> list[str]:
    return page.evaluate("dobbyCheck.lines()")
