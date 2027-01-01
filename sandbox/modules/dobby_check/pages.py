"""Opens a finished page on a desktop and on a phone, tries its values, and says what to mend.

    python -m dobby_check.pages order.html

Beside the page it leaves pictures: order-1440.png and order-390.png as the page opens, and
order-1440-changed.png and order-390-changed.png after its values were changed. A page that is a
sheet for paper is printed too: order-print.pdf, with a picture of each sheet. It leaves the page
open for 20 minutes, and looks for the press that empties it for the next case.

MEND is a fault. LOOK AT is something that only whoever makes the page can decide.
"""

import json
import os
import signal
import sys
from pathlib import Path
from typing import Any

from playwright.sync_api import Browser, Error, Page, sync_playwright

from .emptying import never_emptied
from .left_open import standing_still
from .printing import print_sheets, said_of

_SIZES = [(1440, 900), (390, 844)]
_PHONE = 600
_TALLEST = 12_000  # a page without an end would need a picture of any size
_MOST = 12  # faults that are printed
_MOST_NAMES = 6  # of fields, in one line
_PATIENCE_S = 30  # for one set of values

_IN_THE_PAGE = Path(__file__).with_name("in_the_page.js").read_text(encoding="utf-8")
_FAULTS = "() => window.dobby?.faults ?? []"


class _Look:
    """The faults, each with where it was first seen, and the pictures."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._faults: dict[str, str] = {}
        self._pictures: list[Path] = []
        self._sheets: Path | None = None
        self._unseen: list[str] = []  # fields whose results are out of sight on a phone
        self._kept: list[str] = []  # fields that no press empties
        self._shared: list[str] = []  # classes with styles of the page and of the shelf
        self._english: dict[str, None] = {}  # words of the shelf without a translation
        self._language = ""
        self._where = ""

    def at(self, width: int, height: int, browser: Browser) -> None:
        phone = width <= _PHONE
        page = browser.new_page(
            viewport={"width": width, "height": height}, is_mobile=phone, has_touch=phone
        )
        self._go_to(f"{width} wide")
        page.on("pageerror", lambda error: self._note(f"A script stops: {error.message}"))
        page.on("requestfailed", lambda request: self._note(f"{request.url[:200]} does not load"))
        try:
            self._try(page, width, phone=phone)
        except Error as error:  # such as a script that leaves for another page
            self._break_off(error)
        page.close()

    def in_use(self, browser: Browser) -> None:
        """What shows only once somebody works with the page."""
        self._go_to("left open for 20 minutes")
        try:
            if line := standing_still(browser, self._path, _IN_THE_PAGE):
                self._note(
                    f"“{line}” stands still. Draw it again with setInterval, unless it "
                    "says when something happened"
                )
            self._go_to("while its buttons are pressed")
            page = browser.new_page(viewport={"width": 390, "height": 844})
            page.on("pageerror", lambda error: self._note(f"A script stops: {error.message}"))
            page.on("dialog", lambda dialog: dialog.accept())
            page.add_init_script(_IN_THE_PAGE)
            page.goto(self._path.resolve().as_uri())
            self._kept = never_emptied(page)
            page.close()
        except Error as error:
            self._break_off(error)

    def _break_off(self, error: Error) -> None:
        why = error.message.splitlines()[0]
        self._faults.setdefault("The page breaks off", f"{self._where}: {why}")

    def _try(self, page: Page, width: int, *, phone: bool) -> None:
        page.goto(self._path.resolve().as_uri())
        page.evaluate("document.fonts.ready.then(() => 0)")
        self._see(page)
        self._take(page, str(width))
        if not phone and page.locator("main.dobby-paper").count():
            sheets = self._path.with_name(f"{self._path.stem}-print.pdf")
            self._pictures += print_sheets(page, sheets)
            self._sheets = sheets
        if not page.evaluate("typeof dobby === 'object'"):
            return
        page.evaluate(_IN_THE_PAGE)
        self._shared = page.evaluate("dobbyCheck.sharedClasses()")
        if phone:
            self._go_to(f"{width} wide, while its fields are set")
            self._unseen = page.evaluate("dobbyCheck.unseen()")
        for index, attempt in enumerate(page.evaluate("dobbyCheck.tries()")):
            self._go_to(f"{width} wide, with {_said(attempt)}")
            page.evaluate("dobbyCheck.attempt", attempt)
            self._see(page)
            if not index:
                self._take(page, f"{width}-changed")
        items = page.locator("[data-pick] > li")
        for index in range(items.count()):
            self._go_to(f"{width} wide, item {index + 1} of its lists chosen")
            items.nth(index).evaluate("item => item.click()")
            self._see(page)
        self._language = page.evaluate("document.documentElement.lang")
        self._english |= dict.fromkeys(page.evaluate("dobby.english ?? []"))

    def _go_to(self, where: str) -> None:
        self._where = where
        signal.alarm(_PATIENCE_S)  # Playwright itself waits for a script without an end for ever

    def _note(self, fault: str) -> None:
        self._faults.setdefault(fault, self._where)

    def _see(self, page: Page) -> None:
        for fault in page.evaluate(_FAULTS):
            self._note(fault)

    def _take(self, page: Page, moment: str) -> None:
        picture = self._path.with_name(f"{self._path.stem}-{moment}.png")
        page.screenshot(path=picture, full_page=_height(page) <= _TALLEST)
        self._pictures.append(picture)

    def give_up(self, *_: object) -> None:
        """Nothing in the browser can be asked any more, so this ends here."""
        self._note(f"The page does not answer within {_PATIENCE_S} seconds")
        self.report()
        sys.stdout.flush()
        os._exit(1)

    def report(self) -> int:
        faults = [f"{fault} ({where})" for fault, where in self._faults.items()]
        for fault in faults[:_MOST]:
            print("MEND:", fault)
        if len(faults) > _MOST:
            print(f"MEND: and {len(faults) - _MOST} more. Look again after these.")
        if self._unseen:
            print(
                f"LOOK AT: on a phone the result is out of sight while somebody sets "
                f"{_some(self._unseen)}. The same <output> may stand a second time, beside it."
            )
        if self._kept:
            print(
                f"LOOK AT: no press empties what is filled in: {_some(self._kept)}. If a next case "
                "follows, let all of this begin empty, and set it back with one button: "
                """data-show='{"weight": null, …}'."""
            )
        if self._shared:
            print(
                f"LOOK AT: the page has styles for the class {_some(self._shared)}, which the "
                "shelf gives to parts of its own. Name yours otherwise."
            )
        if self._english:
            words = json.dumps(dict.fromkeys(self._english, "…"), ensure_ascii=False)
            print(
                f"LOOK AT: the shelf does not know {self._language}. These words of its own stay "
                f'English until you give them: records={{"shelf-words": {words}}}. For # it puts '
                "in a number or a name."
            )
        if self._sheets:
            print("PRINTED:", said_of(self._sheets))
        print("LOOK AT:", ", ".join(map(str, self._pictures)))
        return 1 if faults else 0


def _height(page: Page) -> int:
    return page.evaluate("document.documentElement.scrollHeight")


def _said(attempt: dict[str, Any]) -> str:
    if name := attempt.get("empty"):
        return f"{name} emptied"
    return ", ".join(f"{name}={json.dumps(value)}" for name, value in attempt["set"].items())


def _some(names: list[str]) -> str:
    more = len(names) - _MOST_NAMES
    return ", ".join(names[:_MOST_NAMES]) + (f" and {more} more" if more > 0 else "")


def main(path: Path) -> int:
    if not path.is_file():
        print(f"There is no {path}.")
        return 1
    look = _Look(path)
    signal.signal(signal.SIGALRM, look.give_up)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(chromium_sandbox=False)
        for width, height in _SIZES:
            look.at(width, height, browser)
        look.in_use(browser)
        signal.alarm(0)
        browser.close()
    return look.report()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Say which page: python -m dobby_check.pages page.html")
    sys.exit(main(Path(sys.argv[1])))
