"""Opens an HTML deliverable at several sizes, uses it, and reports what went wrong."""

from pathlib import Path
from typing import Any

from offline import ORIGIN, OfflineSite, chromium
from playwright.sync_api import Browser, ConsoleMessage, Page, expect
from playwright.sync_api import Error as BrowserError
from playwright.sync_api import TimeoutError as BrowserTimeout
from report import Unusable, answer

_AXE = Path("/opt/axe/axe.min.js")
_LOAD_MS, _STEP_MS = 20_000, 5_000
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


def browse(request: dict[str, Any], out: Path) -> dict[str, Any]:
    with chromium() as browser:
        return {"visits": [_visit(browser, request, size, out) for size in request["viewports"]]}


def _visit(
    browser: Browser, request: dict[str, Any], viewport: dict[str, Any], out: Path
) -> dict[str, Any]:
    site = OfflineSite(Path(request["root"]))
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
    page = context.new_page()
    console: list[dict[str, str]] = []
    page.on("console", lambda message: _note(console, message))
    page.on(
        "pageerror",
        lambda error: console.append({"level": "exception", "text": str(error)[:1000]}),
    )
    try:
        page.goto(site.url(request["page"]), timeout=_LOAD_MS)
    except BrowserTimeout as error:
        raise Unusable("The page did not finish loading within 20 seconds.") from error
    _settle(page)

    pictures = _Pictures(page, out, viewport["name"])
    pictures.take("loaded")
    findings, axe_problem = _accessibility(page) if request["accessibility"] else ([], "")
    steps = _carry_out(page, site, request["steps"], pictures)
    if steps:
        pictures.take("after-steps")
    state = page.evaluate(_MEASURE)
    result = {
        "viewport": viewport,
        "title": page.title(),
        "text": state["text"][:_MAX_TEXT],
        "screenshots": pictures.names,
        "console": console[:_MAX_MESSAGES],
        "failed_requests": site.failures[:_MAX_MESSAGES],
        "steps": steps,
        "accessibility": findings,
        "accessibility_error": axe_problem,
        "overflows_sideways": state["width"] > viewport["width"] + 1,
        "broken_images": state["broken"][:_MAX_MESSAGES],
    }
    context.close()
    return result


class _Pictures:
    def __init__(self, page: Page, out: Path, prefix: str) -> None:
        self._page, self._out, self._prefix = page, out, prefix
        self.names: list[str] = []

    def take(self, moment: str) -> None:
        name = f"{self._prefix}-{moment}.png"
        # A page without an end would otherwise need an image of unbounded size.
        tall = self._page.evaluate("document.documentElement.scrollHeight") > 12_000
        self._page.screenshot(path=self._out / name, full_page=not tall, timeout=_LOAD_MS)
        self.names.append(name)


def _settle(page: Page) -> None:
    try:
        page.wait_for_load_state("networkidle", timeout=3000)
    except BrowserTimeout:
        return  # pages that poll never become idle


def _note(console: list[dict[str, str]], message: ConsoleMessage) -> None:
    # Chromium also prints every failed request here. Those are reported on their own.
    if message.type in ("error", "warning") and not message.text.startswith(_FAILED_REQUEST):
        place = message.location
        where = f"{place.get('url', '')}:{place.get('lineNumber', '')}"
        console.append({"level": message.type, "text": message.text[:1000], "location": where})


def _accessibility(page: Page) -> tuple[list[dict[str, Any]], str]:
    try:
        page.evaluate(_AXE.read_text())
        return page.evaluate(_RUN_AXE, _MAX_EXAMPLES), ""
    except BrowserError as error:
        return [], error.message[:500]


def _carry_out(
    page: Page, site: OfflineSite, steps: list[dict[str, str]], pictures: _Pictures
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    broken_at = None
    for index, step in enumerate(steps):
        result: dict[str, Any] = {"index": index, "do": step["do"], "ok": False}
        results.append(result)
        if broken_at is not None:
            result["error"] = f"Not tried, because step {broken_at} failed."
            continue
        try:
            result["text"] = _step(page, site, step, index, pictures)[:_MAX_TEXT]
            result["ok"] = True
        except (AssertionError, BrowserError) as error:
            result["error"] = str(error).strip()[:1000]
            # A wrong expectation is a finding; a failed action leaves the page in a wrong state.
            if not step["do"].startswith("expect"):
                broken_at = index
    return results


def _step(
    page: Page, site: OfflineSite, step: dict[str, str], index: int, pictures: _Pictures
) -> str:
    target, value = step["target"], step["value"]
    if step["do"] == "goto":
        # The value is part of an address, so it may carry a query and a fragment.
        answer = page.goto(f"{ORIGIN}/{value.lstrip('/')}", timeout=_LOAD_MS)
        if answer and not answer.ok:
            raise BrowserError(f"There is no page {value!r} under the web root.")
        return ""
    if step["do"] == "screenshot":
        pictures.take(f"step-{index}")
        return ""
    if step["do"] == "press" and not target:
        page.keyboard.press(value)
        return ""
    element = page.locator(target or "body").first
    match step["do"]:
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


if __name__ == "__main__":
    answer(browse)
