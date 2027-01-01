"""Looks for the press that empties a page for the next case."""

from itertools import count
from time import monotonic

from playwright.sync_api import Error, Page

_MANY = 4  # fields that nobody wants to empty one by one
_SECONDS = 15  # for all buttons of a page together


def never_emptied(page: Page) -> list[str]:
    """What nobody can empty with one press, on a page with many fields and ticks. Such a press
    takes more than half of them back: a known figure may stay. Nothing if there was no time."""
    filled = page.evaluate("dobbyCheck.fillInAll()")
    if len(filled) < _MANY:
        return []
    until = monotonic() + _SECONDS
    for before in count():
        if monotonic() > until:
            break
        left = _press_next(page, len(filled) / 2, before)
        if left is None:
            return filled
        if left < len(filled) / 2:
            return []
        page.evaluate("dobbyCheck.fillInAll()")
    return []


def _press_next(page: Page, few: float, before: int) -> int | None:
    try:
        return page.evaluate("dobbyCheck.pressNext", [few, before])
    except Error as error:
        if "context was destroyed" not in error.message:
            raise
    # The button opened the page anew, which may empty it, and may do so twice.
    opened = "() => document.readyState === 'complete' && [dobbyCheck.countFilled()]"
    return page.wait_for_function(opened).json_value()[0]
