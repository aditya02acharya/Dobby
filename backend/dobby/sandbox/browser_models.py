"""What the browser in the sandbox is asked and answers. `sandbox/CLIENT.md` describes it."""

from collections.abc import Sequence
from typing import Literal

from .models import Answer, ResultFile


class Viewport(Answer):
    name: str
    width: int
    height: int


class Step(Answer):
    """One interaction or expectation; the possible values of `do` are in `sandbox/CLIENT.md`."""

    do: str
    target: str = ""  # a Playwright selector
    value: str = ""
    hidden: bool = False  # for click, check and fill: also when the element is out of sight


class BrowseRequest(Answer):
    path: str  # an HTML file in the workspace
    root: str = "."  # folder that is served as the site
    steps: Sequence[Step] = ()  # carried out once for each viewport
    viewports: Sequence[Viewport] = ()  # none: a desktop and a phone, as the service has them
    color_scheme: Literal["light", "dark"] = "light"
    reduced_motion: bool = False
    accessibility: bool = True
    # "site": served as a site of its own. "preview": in a frame, as the web app shows it. "file":
    # opened from disk, as whoever receives it does.
    view: Literal["site", "preview", "file"] = "site"
    policy: str = ""  # the Content-Security-Policy that the preview sends
    frame: str = ""  # the `sandbox` attribute of its frame
    script: str = ""  # what the preview runs in the page before the page's own scripts
    operate: bool = False  # try every control, by mouse and by keyboard
    timeout_s: float = 90


class StepResult(Answer):
    index: int
    do: str
    ok: bool
    text: str = ""
    timed_out: bool = False  # it came to the end of its time, which says nothing about the page
    error: str = ""


class ConsoleMessage(Answer):
    level: str
    text: str
    location: str = ""


class FailedRequest(Answer):
    url: str
    kind: str
    reason: str  # "offline": needs the internet, so it was never attempted | "missing"


class AccessibilityFinding(Answer):
    rule: str
    impact: str
    help: str
    count: int
    examples: list[str] = []


class ControlTried(Answer):
    name: str
    selector: str
    by: str  # "mouse" | "keyboard"
    error: str = ""
    changed: bool = False  # whether anything on the page was different afterwards


class Visit(Answer):
    viewport: Viewport
    title: str
    text: str
    screenshots: list[ResultFile] = []
    console: list[ConsoleMessage] = []
    failed_requests: list[FailedRequest] = []
    steps: list[StepResult] = []
    accessibility: list[AccessibilityFinding] = []
    accessibility_error: str = ""  # not empty: the check did not run, so no findings mean nothing
    overflows_sideways: bool = False
    broken_images: list[str] = []
    controls: list[ControlTried] = []  # with `BrowseRequest.operate`
    controls_left: list[str] = []  # names of those that never could be used
    controls_untried: list[str] = []  # there was no time for them, in one way at least


class BrowseResult(Answer):
    result_id: str
    visits: list[Visit]
