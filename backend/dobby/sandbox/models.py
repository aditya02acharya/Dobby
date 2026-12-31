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


class Unpacked(Answer):
    files: int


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
    too_many_processes: bool = False
    duration_ms: int = 0
    changed_files: list[ChangedFile] = []  # without caches; `Sandbox.exec` leaves those out
    changes_left_out: int = 0  # by the service, when a program changed a great many files
    hidden_changes: int = 0  # left out in all

    @property
    def ok(self) -> bool:
        stopped = self.timed_out or self.cancelled or self.too_many_processes
        return self.exit_code == 0 and not stopped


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
    max_file_bytes: int = 256 * 1024 * 1024  # of an upload
    isolation: Isolation | None = None  # None until the first check has finished
