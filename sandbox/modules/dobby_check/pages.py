"""Opens a finished page on a desktop and on a phone, tries its values, and says what to mend.

    python -m dobby_check.pages order.html

Beside the page it leaves pictures: order-1440.png and order-390.png as the page opens, and
order-1440-changed.png and order-390-changed.png after its values were changed. A page that is a
sheet for paper is printed too: order-print.pdf, with a picture of each sheet.
"""

import json
import os
import signal
import sys
from pathlib import Path
from typing import Any

from playwright.sync_api import Browser, Error, Page, sync_playwright

from .printing import print_sheets, said_of

_SIZES = [(1440, 900), (390, 844)]
_PHONE = 600
_TALLEST = 12_000  # a page without an end would need a picture of any size
_MOST = 12  # faults that are printed
_PATIENCE_S = 30  # for one set of values

# What can be set, one thing at a time, at most 61 values of each. First everything at once, each at
# the end that is further from where it begins. A press on an item of a list chooses it.
_TRY = """() => {
  const fields = [...document.querySelectorAll(':is(main, aside) :is(input, select)[name]')];
  const spread = (last) =>
    [...new Set(Array.from({length: 61}, (_, n) => Math.round(last * n / 60)))];
  const valuesOf = (field) => {
    if (field.type === 'checkbox') return [false, true];
    if (field.type === 'radio') return [field.value];
    if (field.localName === 'select') {
      return spread(field.options.length - 1).map((at) => field.options[at]?.value ?? '');
    }
    const [low, high] = [Number(field.min), Number(field.max)];
    if (!['range', 'number'].includes(field.type) || !(high > low)) return [];
    const step = Number(field.step) || (high - low) / 60;
    const count = Math.floor((high - low) / step + 1e-6);
    return spread(count).map((n) => Number((low + n * step).toPrecision(14)));
  };
  const all = {}, single = [];
  for (const field of fields) {
    const values = valuesOf(field), now = dobby.now[field.name];
    for (const value of values) if (value !== now) single.push({[field.name]: value});
    const far = typeof now === 'number' && now - values[0] > values.at(-1) - now
      ? values[0] : values.at(-1);
    if (values.length && far !== now) all[field.name] = far;
  }
  const said = [...document.querySelectorAll('[data-show]:not([disabled])')]
    .map((each) => JSON.parse(each.dataset.show));
  return [...(Object.keys(all).length ? [all] : []), ...said, ...single];
}"""
_SET = """(to) => {
  dobby.set(Object.fromEntries([...dobby.changed].map((name) => [name, null])));
  dobby.set(to);
}"""
# Whether somebody who sets this field on a phone sees what comes of it: something that the headline
# says too, if the headline changes, and else anything that changes. The other fields have a value
# meanwhile, as a page may wait for all of them before it shows a result.
_IS_SEEN = """({filled, name, values}) => {
  const field = [...document.querySelectorAll(':is(main, aside) :is(input, select)')]
    .find((each) => each.name === name);
  if (!field) return true;
  dobby.set(filled);
  const place = field.closest('label') ?? field;
  if (!place.getClientRects().length) return true;
  place.scrollIntoView({block: 'center', behavior: 'instant'});
  const parts = [...document.querySelectorAll('output[name], [data-when], main svg')]
    .filter((each) => each.getAttribute('name') !== name);
  const look = () => parts.map((part) => {
    const {top, bottom, height} = part.getBoundingClientRect();
    const words = part.localName === 'svg' ? part.outerHTML : part.textContent;
    return {says: height ? words : '', seen: height > 0 && bottom > 0 && top < innerHeight};
  });
  const about = (part) => part.getAttribute('name') ?? part.dataset.when;
  const before = look();
  const changed = new Set(), seen = new Set();
  for (const value of values) {
    dobby.set({[name]: value});
    for (const [at, now] of look().entries()) {
      if (now.says === before[at].says) continue;
      changed.add(parts[at]);
      if (now.seen || before[at].seen) seen.add(parts[at]);
    }
  }
  const inHeadline = [...changed].filter((part) => part.closest('h1')).map(about);
  if (!inHeadline.length) return seen.size > 0 || !changed.size;
  return [...seen].some((part) => inHeadline.includes(about(part)));
}"""
_FAULTS = "() => window.dobby?.faults ?? []"


class _Look:
    """The faults, each with where it was first seen, and the pictures."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._faults: dict[str, str] = {}
        self._pictures: list[Path] = []
        self._sheets: Path | None = None
        self._unseen: list[str] = []  # fields whose results are out of sight on a phone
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
            why = error.message.splitlines()[0]
            self._faults.setdefault("The page breaks off", f"{self._where}: {why}")
        page.close()

    def _try(self, page: Page, width: int, *, phone: bool) -> None:
        page.goto(self._path.resolve().as_uri())
        page.evaluate("document.fonts.ready.then(() => 0)")
        self._see(page)
        self._take(page, str(width))
        if not phone and page.locator("main.paper").count():
            sheets = self._path.with_name(f"{self._path.stem}-print.pdf")
            self._pictures += print_sheets(page, sheets)
            self._sheets = sheets
        if not page.evaluate("typeof dobby === 'object'"):
            return
        tries = page.evaluate(_TRY)
        if phone:
            self._look_for_results(page, width, tries)
        for index, values in enumerate(tries):
            self._go_to(f"{width} wide, with {_said(values)}")
            page.evaluate(_SET, values)
            self._see(page)
            if not index:
                self._take(page, f"{width}-changed")
        items = page.locator("[data-pick] > li")
        for index in range(items.count()):
            self._go_to(f"{width} wide, item {index + 1} of its lists chosen")
            items.nth(index).evaluate("item => item.click()")
            self._see(page)

    def _look_for_results(self, page: Page, width: int, tries: list[dict[str, Any]]) -> None:
        each: dict[str, list[Any]] = {}
        for name, value in (next(iter(one.items())) for one in tries if len(one) == 1):
            if value is not None:
                each.setdefault(name, []).append(value)
        filled = {name: values[len(values) // 2] for name, values in each.items()}
        for name, values in each.items():
            self._go_to(f"{width} wide, while {name} is set")
            ends = [values[0], values[-1]]
            if not page.evaluate(_IS_SEEN, {"filled": filled, "name": name, "values": ends}):
                self._unseen.append(name)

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
                f"{', '.join(self._unseen)}. The same <output> may stand a second time, beside it."
            )
        if self._sheets:
            print("PRINTED:", said_of(self._sheets))
        print("LOOK AT:", ", ".join(map(str, self._pictures)))
        return 1 if faults else 0


def _height(page: Page) -> int:
    return page.evaluate("document.documentElement.scrollHeight")


def _said(values: dict[str, Any]) -> str:
    return ", ".join(f"{name}={json.dumps(value)}" for name, value in values.items())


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
        signal.alarm(0)
        browser.close()
    return look.report()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Say which page: python -m dobby_check.pages page.html")
    sys.exit(main(Path(sys.argv[1])))
