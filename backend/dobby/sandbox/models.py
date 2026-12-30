"""What the sandbox service answers. Its side of these is described in `sandbox/CLIENT.md`.

Fields that a newer service adds are ignored, so that the two images can be updated separately.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict

type CellValue = str | float | int | bool | None


class Answer(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)


# --- Files ------------------------------------------------------------------


class SandboxFile(Answer):
    path: str
    size: int
    sha256: str


class FileList(Answer):
    files: list[SandboxFile]
    total_bytes: int
    truncated: bool = False  # more files exist than are listed


class ChangedFile(Answer):
    path: str
    change: Literal["created", "modified", "deleted"]
    size: int = 0


# --- Running programs -------------------------------------------------------


class ExecResult(Answer):
    run_id: str
    exit_code: int | None  # negative: ended by that signal; None: never started
    stdout: str
    stderr: str
    truncated: bool = False  # the middle of stdout or stderr was dropped
    timed_out: bool = False
    cancelled: bool = False
    out_of_memory: bool = False
    disk_full: bool = False
    duration_ms: int = 0
    changed_files: list[ChangedFile] = []  # without caches; `Sandbox.exec` leaves those out
    changes_left_out: int = 0  # by the service, when a program changed a great many files
    hidden_changes: int = 0  # left out in all

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and not (self.timed_out or self.cancelled)


# --- Inspecting deliverables ------------------------------------------------


class ResultFile(Answer):
    """Produced by the service itself, where the job's own programs cannot alter it."""

    name: str
    size: int
    sha256: str


class PageImage(ResultFile):
    number: int
    width: int
    height: int


class RenderResult(Answer):
    result_id: str
    pdf: ResultFile
    pages: list[PageImage]
    page_count: int  # more than len(pages) when the page limit was reached
    engine: str
    notes: list[str] = []


class InputCell(Answer):
    cell: str
    before: CellValue
    after: CellValue
    was_formula: bool = False


class FormulaCell(Answer):
    cell: str
    formula: str
    before: CellValue
    after: CellValue
    changed: bool
    depends_on_set: bool
    error: str | None = None


class RecalculateResult(Answer):
    result_id: str
    file: ResultFile
    inputs: list[InputCell]
    formulas: list[FormulaCell]
    formula_count: int
    error_count: int
    truncated: bool = False


class Viewport(Answer):
    name: str
    width: int
    height: int


class Step(Answer):
    """One interaction or expectation; the possible values of `do` are in `sandbox/CLIENT.md`."""

    do: str
    target: str = ""  # a Playwright selector
    value: str = ""


class StepResult(Answer):
    index: int
    do: str
    ok: bool
    text: str = ""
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


class BrowseResult(Answer):
    result_id: str
    visits: list[Visit]


# --- Health -----------------------------------------------------------------


class Isolation(Answer):
    landlock_enforced: bool = False
    problems: list[str] = []
    checked_at: str = ""


class Health(Answer):
    status: str
    running: int = 0
    waiting: int = 0
    free_bytes: int = 0
    isolation: Isolation | None = None  # None until the first check has finished
