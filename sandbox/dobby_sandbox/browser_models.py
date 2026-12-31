"""Requests to the browser and what it reports. CLIENT.md documents these for the backend."""

from typing import Literal

from pydantic import Field, field_validator

from .models import Model, Name, ResultFile


class Viewport(Model):
    name: Name
    width: int = Field(ge=200, le=4000)
    height: int = Field(ge=200, le=4000)


DEFAULT_VIEWPORTS = [
    Viewport(name="desktop", width=1280, height=800),
    Viewport(name="phone", width=390, height=844),
]


class Step(Model):
    """One interaction or expectation. `target` is a Playwright selector, `value` what to enter."""

    do: Literal[
        "click",
        "fill",
        "select",
        "press",
        "hover",
        "check",
        "wait_for",
        "expect_visible",
        "expect_hidden",
        "expect_text",
        "read_text",
        "goto",
        "screenshot",
        "reload",
        "expect_value",  # `value` is "attribute=value"
    ]
    target: str = ""
    value: str = ""
    # For click, check and fill, on a page that shows its parts one by one: use the element by
    # script when it is out of sight, and pass over a click when there is no such element.
    hidden: bool = False


class BrowseRequest(Model):
    path: str  # an HTML file in the workspace
    root: str = "."  # folder served as the web root
    steps: list[Step] = Field(default=[], max_length=100)
    viewports: list[Viewport] = Field(default=DEFAULT_VIEWPORTS, min_length=1, max_length=6)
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
    timeout_s: float = Field(default=90, gt=0, le=600)

    @field_validator("viewports")
    @classmethod
    def _names_differ(cls, viewports: list[Viewport]) -> list[Viewport]:
        if len({viewport.name for viewport in viewports}) < len(viewports):
            raise ValueError("Each viewport needs a name of its own.")
        return viewports


class StepResult(Model):
    index: int
    do: str
    ok: bool
    text: str = ""  # what read_text or expect_text found
    timed_out: bool = False  # it came to the end of its time, which says nothing about the page
    error: str = ""


class FailedRequest(Model):
    url: str
    kind: str  # "script", "image", ...
    reason: Literal["offline", "missing"]  # offline: outside the workspace, never attempted


class ConsoleMessage(Model):
    level: Literal["error", "warning", "exception"]
    text: str
    location: str = ""


class AccessibilityFinding(Model):
    rule: str
    impact: str  # "minor" | "moderate" | "serious" | "critical"
    help: str
    count: int
    examples: list[str]


class ControlTried(Model):
    name: str
    selector: str
    by: Literal["mouse", "keyboard"]
    error: str = ""
    changed: bool  # whether anything on the page was different afterwards


class Visit(Model):
    """The page loaded once at one viewport, with every step carried out."""

    viewport: Viewport
    title: str
    text: str  # visible text after the last step, shortened
    screenshots: list[ResultFile]
    console: list[ConsoleMessage]
    failed_requests: list[FailedRequest]
    steps: list[StepResult]
    accessibility: list[AccessibilityFinding]
    accessibility_error: str = ""  # set when the check could not run; then no findings mean nothing
    overflows_sideways: bool
    broken_images: list[str]
    controls: list[ControlTried] = Field(default=[])  # with `operate`
    controls_left: list[str] = Field(default=[])  # names of those that never could be used
    controls_untried: list[str] = Field(
        default=[]
    )  # there was no time for them, in one way at least


class BrowseResult(Model):
    result_id: str
    visits: list[Visit]
