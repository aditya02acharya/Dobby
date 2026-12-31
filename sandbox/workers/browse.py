"""Opens an HTML deliverable at several sizes, uses it, and reports what went wrong."""

import time
from pathlib import Path
from typing import Any

from offline import OfflineSite, chromium, new_page
from operating import WATCH, Tried, operate
from playwright.sync_api import Browser, ConsoleMessage, Frame, Locator, Page, expect
from playwright.sync_api import Error as BrowserError
from playwright.sync_api import TimeoutError as BrowserTimeout
from report import Unusable, answer

_AXE = Path("/opt/axe/axe.min.js")
_LOAD_MS, _STEP_MS, _SHORT_MS = 20_000, 5_000, 2_000
_MAX_MESSAGES, _MAX_TEXT, _MAX_EXAMPLES = 100, 8_000, 5
_PHONE_WIDTH = 600
_FAILED_REQUEST = "Failed to load resource"
_RUN_AXE = """async (limit) => {
  const report = await axe.run(document, {resultTypes: ['violations']});
  return report.violations.map(v => ({
    rule: v.id, impact: v.impact || 'minor', help: v.help, count: v.nodes.length,
    examples: v.nodes.slice(0, limit)
      .map(n => n.target.flat().join(' ') + ': ' + n.html.slice(0, 200)),
  }));
}"""
_MEASURE = """() => ({
  width: document.documentElement.scrollWidth,
  broken: [...document.images].filter(i => i.complete && i.src && !i.naturalWidth).map(i => i.src),
  text: document.body ? document.body.innerText : '',
})"""


# What a person sees of a field is its property; an attribute only says how it began.
_READ = """(e, name) => {
  const live = ['value', 'checked', 'selected', 'disabled', 'open'].includes(name);
  const found = live && name in e ? e[name] : e.getAttribute(name);
  return found === null || found === false ? '' : String(found);
}"""


def browse(request: dict[str, Any], out: Path) -> dict[str, Any]:
    with chromium() as browser:
        sizes = request["viewports"]
        # What the keyboard does is the same at every size, and nobody has one beside a phone.
        widest = max(range(len(sizes)), key=lambda index: sizes[index]["width"])
        visits = [
            _visit(browser, request, size, out, keyboard=index == widest)
            for index, size in enumerate(sizes)
        ]
    return {"visits": visits}


class _View:
    """The page as this request wants it opened: as a site, in a frame, or from disk."""

    def __init__(self, page: Page, site: OfflineSite, request: dict[str, Any]) -> None:
        self.page, self._site = page, site
        self.touch: bool = page.evaluate("navigator.maxTouchPoints > 0")
        self.notes: list[dict[str, str]] = []
        path = request["page"]
        if request["view"] == "preview":
            self._address = site.framed(path, request["frame"], request["policy"])
        else:
            self._address = site.url(path)
        page.on("console", self._heard)
        page.on("pageerror", self._failed)

    @property
    def frame(self) -> Frame:
        """What holds the page itself."""
        inner = self.page.frame(name=self._site.frame_name) if self._site.frame_name else None
        return inner or self.page.main_frame

    def open(self) -> None:
        """Until it has loaded. Only the first time it is worth to wait for what loads later."""
        first = self.page.url == "about:blank"
        self.page.goto(self._address, timeout=_LOAD_MS)
        try:
            if first:
                self.page.wait_for_load_state("networkidle", timeout=3000)
        except BrowserTimeout:
            return  # pages that poll never become idle

    def go(self, relative: str) -> None:
        answer = self.frame.goto(self._site.address(relative), timeout=_LOAD_MS)
        if answer and answer.status >= 400:
            raise BrowserError(f"There is no page {relative!r} under the web root.")

    def leads_nowhere(self, address: str) -> bool:
        return address.startswith(self._site.address("")) and not self._site.has(address)

    def problems(self) -> list[dict[str, str]]:
        """What a request to outside made Chromium say is left out: it is reported as a request."""
        refused = [failure["url"] for failure in self._site.failures]
        return [
            note
            for note in self.notes
            if "Content Security Policy" not in note["text"]
            or not any(f"'{url}'" in note["text"] for url in refused)
        ]

    def _heard(self, message: ConsoleMessage) -> None:
        # Chromium also prints every failed request here. Those are reported on their own.
        if message.type in ("error", "warning") and not message.text.startswith(_FAILED_REQUEST):
            place = message.location
            where = f"{place.get('url', '')}:{place.get('lineNumber', '')}"
            self.notes.append(
                {"level": message.type, "text": message.text[:1000], "location": where}
            )

    def _failed(self, error: BrowserError) -> None:
        self.notes.append({"level": "exception", "text": str(error)[:1000]})


def _visit(
    browser: Browser, request: dict[str, Any], viewport: dict[str, Any], out: Path, keyboard: bool
) -> dict[str, Any]:
    site = OfflineSite(Path(request["root"]), from_disk=request["view"] == "file")
    phone = viewport["width"] <= _PHONE_WIDTH
    context = browser.new_context(
        viewport={"width": viewport["width"], "height": viewport["height"]},
        is_mobile=phone,
        has_touch=phone,
        color_scheme=request["color_scheme"],
        reduced_motion="reduce" if request["reduced_motion"] else "no-preference",
        service_workers="block",
    )
    context.set_default_timeout(_STEP_MS)
    expect.set_options(timeout=_STEP_MS)
    site.attach(context)
    if request["operate"]:
        context.add_init_script(WATCH)
    if request["view"] == "preview" and request["script"]:
        context.add_init_script(request["script"])
    page = new_page(context)
    # Without a listener a dialog is dismissed; a person who presses a button means yes.
    page.on("dialog", lambda dialog: dialog.accept())
    view = _View(page, site, request)
    try:
        view.open()
    except BrowserTimeout as error:
        raise Unusable("The page did not finish loading within 20 seconds.") from error

    pictures = _Pictures(view, out, viewport["name"])
    pictures.take("loaded")
    findings, axe_problem = _accessibility(view.frame) if request["accessibility"] else ([], "")
    steps = _carry_out(view, request["steps"], pictures)
    if steps:
        pictures.take("after-steps")
    state = view.frame.evaluate(_MEASURE)
    title = view.frame.title()
    # From here on the page is tried, and what goes wrong belongs to the control that did it.
    console, failed = view.problems()[:_MAX_MESSAGES], site.failures[:_MAX_MESSAGES]
    tried = _try_controls(view, keyboard) if request["operate"] else Tried()
    result = {
        "viewport": viewport,
        "title": title,
        "text": state["text"][:_MAX_TEXT],
        "screenshots": pictures.names,
        "console": console,
        "failed_requests": failed,
        "steps": steps,
        "accessibility": findings,
        "accessibility_error": axe_problem,
        "overflows_sideways": state["width"] > viewport["width"] + 1,
        "broken_images": state["broken"][:_MAX_MESSAGES],
        "controls": tried.controls,
        "controls_left": tried.left,
        "controls_untried": tried.untried,
    }
    context.close()
    return result


def _try_controls(view: _View, keyboard: bool) -> Tried:
    tried = operate(view, "mouse")
    if keyboard and not tried.stuck:
        also = operate(view, "keyboard")
        tried.controls += also.controls
        tried.left = list(dict.fromkeys(tried.left + also.left))
        tried.untried = list(dict.fromkeys(tried.untried + also.untried))
    return tried


class _Pictures:
    def __init__(self, view: _View, out: Path, prefix: str) -> None:
        self._view, self._out, self._prefix = view, out, prefix
        self.names: list[str] = []

    def take(self, moment: str) -> None:
        name = f"{self._prefix}-{moment}.png"
        page = self._view.page
        # A page without an end would otherwise need an image of unbounded size.
        tall = page.evaluate("document.documentElement.scrollHeight") > 12_000
        page.screenshot(path=self._out / name, full_page=not tall, timeout=_LOAD_MS)
        self.names.append(name)


def _accessibility(frame: Frame) -> tuple[list[dict[str, Any]], str]:
    try:
        frame.evaluate(_AXE.read_text())
        return frame.evaluate(_RUN_AXE, _MAX_EXAMPLES), ""
    except BrowserError as error:
        return [], error.message[:500]


def _carry_out(
    view: _View, steps: list[dict[str, Any]], pictures: _Pictures
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    broken_at = None
    for index, step in enumerate(steps):
        result: dict[str, Any] = {"index": index, "do": step["do"], "ok": False}
        results.append(result)
        if step["do"] == "reload":
            broken_at = None  # the page is as it was at first
        if broken_at is not None:
            result["error"] = f"Not tried, because step {broken_at} failed."
            continue
        try:
            result["text"] = _step(view, step, index, pictures)[:_MAX_TEXT]
            result["ok"] = True
        except (AssertionError, BrowserError) as error:
            result["error"] = str(error).strip()[:1000]
            result["timed_out"] = _ran_out_of_time(view, step, error)
            # A wrong expectation is a finding; a failed action leaves the page in a wrong state.
            if not step["do"].startswith("expect"):
                broken_at = index
    return results


def _ran_out_of_time(view: _View, step: dict[str, Any], error: Exception) -> bool:
    """Whether the step only came to the end of its time, which says nothing about the page.

    Playwright reports everything it waited for in vain as a time limit. What the page shows now,
    if it answers at all, is a finding: the element is not there, or cannot be used.
    """
    try:
        view.frame.locator(":root").evaluate("1", timeout=_SHORT_MS)
    except BrowserError:
        return True
    if not isinstance(error, BrowserTimeout):
        return False
    if not step["target"]:
        return True
    found = view.frame.locator(step["target"])
    try:
        return found.count() > 0 and _could_be_done(found.first, step["do"], step["value"])
    except BrowserTimeout:
        return True


_HAS_OPTION = "(e, wanted) => [...e.options].some(o => o.value === wanted || o.label === wanted)"


def _could_be_done(element: Locator, do: str, value: str) -> bool:
    """Whether the page would let a person do it now."""
    match do:
        case "click" | "check" | "hover":
            try:
                element.click(trial=True)
            except BrowserTimeout:  # out of sight, switched off, or something lies over it
                return False
            return True
        case "fill":
            return element.is_visible() and element.is_editable(timeout=_SHORT_MS)
        case "select":
            usable = element.is_visible() and element.is_enabled(timeout=_SHORT_MS)
            return usable and element.evaluate(_HAS_OPTION, value, timeout=_SHORT_MS)
    return True


def _step(view: _View, step: dict[str, Any], index: int, pictures: _Pictures) -> str:
    target, value = step["target"], step["value"]
    match step["do"]:
        case "goto":
            view.go(value)
            return ""
        case "reload":
            view.open()
            return ""
        case "screenshot":
            pictures.take(f"step-{index}")
            return ""
        case "press" if not target:
            view.frame.evaluate("window.focus()")
            view.page.keyboard.press(value)
            return ""
    found = view.frame.locator(target or "body")
    if step["do"] == "expect_value":
        return _expect_value(found, value)
    if step["do"] in ("click", "check", "fill") and step["hidden"]:
        return _use_anyhow(found, step["do"], value)
    return _use(found.first, step["do"], value)


def _use(element: Locator, do: str, value: str) -> str:
    match do:
        case "click":
            element.click()
        case "fill":
            element.fill(value)
        case "select":
            element.select_option(value)
        case "press":
            element.press(value)
        case "hover":
            element.hover()
        case "check":
            element.check()
        case "wait_for" | "expect_visible":
            expect(element).to_be_visible()
        case "expect_hidden":
            expect(element).to_be_hidden()
        case "expect_text":
            expect(element).to_contain_text(value)
            return element.inner_text()
        case "read_text":
            return element.inner_text()
    return ""


# Does by script what a person would do once the element is in sight. An option belongs to a list,
# and a button may stand for an answer.
_ANYHOW = """(e, [act, value]) => {
  const tell = (each) => ['input', 'change'].forEach(
    name => each.dispatchEvent(new Event(name, {bubbles: true})));
  if (act === 'fill') { e.value = value; tell(e); }
  else if (e.localName === 'option') { e.selected = true; tell(e.closest('select')); }
  else if (act !== 'check' || !e.checked) e.click();
}"""


def _use_anyhow(found: Locator, do: str, value: str) -> str:
    """For a page that shows its parts one by one: also when the element is out of sight."""
    if do == "click" and not found.count():
        return "There is no such element."
    element = found.first
    by_hand = element.evaluate("e => e.localName !== 'option' && e.type !== 'range'")
    in_sight = by_hand and element.is_visible()
    if in_sight and do == "fill":
        element.fill(value)
        return ""
    if in_sight:
        try:
            element.click(timeout=_SHORT_MS)
            return ""
        except BrowserError:  # a drawn tick box lies over the real one, or beside the screen
            if not element.is_enabled():
                raise
    element.evaluate(_ANYHOW, [do, value])
    return "Used by script, because it was out of reach." if by_hand else ""


def _expect_value(found: Locator, value: str) -> str:
    """Wait until an attribute has this value. An element that is not there has none."""
    name, _, wanted = value.partition("=")
    ends = time.monotonic() + _SHORT_MS / 1000
    while True:
        there = found.count() > 0
        now = found.first.evaluate(_READ, name) if there else ""
        if now == wanted:
            return now
        if time.monotonic() > ends:
            is_ = f"{now!r}" if there else "missing, as the element is"
            raise AssertionError(f"Expected {name} to be {wanted!r}. It is {is_}.")
        found.page.wait_for_timeout(50)


if __name__ == "__main__":
    answer(browse)
