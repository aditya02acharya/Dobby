"""Requests and responses. CLIENT.md documents these for the backend."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Name = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")]
"""A job or run id. Safe as a directory name."""

CellValue = str | float | int | bool | None


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- Files ------------------------------------------------------------------


class FileInfo(Model):
    path: str
    size: int
    sha256: str


class FileList(Model):
    files: list[FileInfo]
    total_bytes: int
    truncated: bool = False  # more files exist than are listed, or some could not be read


class ArchiveResult(Model):
    files: int  # folders are not counted
    total_bytes: int


class ChangedFile(Model):
    path: str
    change: Literal["created", "modified", "deleted"]
    size: int = 0


# --- Running programs -------------------------------------------------------


class ExecRequest(Model):
    argv: list[str] | None = Field(default=None, min_length=1)
    shell: str | None = Field(default=None, min_length=1)  # run by bash
    stdin: str = ""
    timeout_s: float | None = Field(default=None, gt=0)
    env: dict[str, str] = {}
    cwd: str = "."  # relative to the workspace
    run_id: Name | None = None  # choose one to be able to cancel
    loopback: bool = False  # TCP on 127.0.0.1, for programs that start and test a server


class ExecResult(Model):
    run_id: str
    exit_code: int | None  # negative: ended by that signal; None: never started
    stdout: str
    stderr: str
    truncated: bool  # the middle of stdout or stderr was dropped
    timed_out: bool
    cancelled: bool
    out_of_memory: bool
    disk_full: bool
    too_many_processes: bool
    duration_ms: int
    changed_files: list[ChangedFile]
    changes_left_out: int  # a program can change more files than anybody would read about
    processes_left: int  # still alive after the run was ended; always 0 unless something is wrong


class CancelResult(Model):
    run_id: str
    processes_left: int


# --- Results the service produces -------------------------------------------


class ResultFile(Model):
    """Kept outside the workspace, where the job's own programs cannot alter it."""

    name: str  # GET /jobs/{job}/results/{result_id}/{name}
    size: int
    sha256: str


class PageImage(ResultFile):
    number: int
    width: int
    height: int


class RenderRequest(Model):
    path: str
    format: Literal["pages"] = "pages"
    dpi: int = Field(default=110, ge=40, le=300)
    first_page: int = Field(default=1, ge=1)
    max_pages: int = Field(default=100, ge=1, le=400)
    timeout_s: float = Field(default=120, gt=0, le=600)


class RenderResult(Model):
    result_id: str
    pdf: ResultFile
    pages: list[PageImage]
    page_count: int  # pages in the PDF; more than len(pages) when max_pages was reached
    engine: Literal["libreoffice", "chromium", "pillow", "original"]
    notes: list[str]


class RecalculateRequest(Model):
    path: str
    set: dict[str, CellValue] = {}  # "Sheet!A1" -> value; "=..." sets a formula
    timeout_s: float = Field(default=120, gt=0, le=600)


class InputCell(Model):
    cell: str
    before: CellValue
    after: CellValue
    was_formula: bool  # setting it replaced a formula, so this is not really an input


class FormulaCell(Model):
    cell: str
    formula: str
    before: CellValue
    after: CellValue
    changed: bool
    depends_on_set: bool  # refers to a cell that was set, directly or through other cells
    error: str | None  # "#DIV/0!" and the like, after the change


class RecalculateResult(Model):
    result_id: str
    file: ResultFile  # the recalculated copy, with cell values stored in it
    inputs: list[InputCell]
    formulas: list[FormulaCell]
    formula_count: int
    error_count: int
    truncated: bool  # formula_count is larger than len(formulas)


# --- Health -----------------------------------------------------------------


class Probe(Model):
    """`reached` is None when the attempt itself could not be made or read."""

    target: str
    reached: bool | None
    detail: str


class Isolation(Model):
    landlock_abi: int  # 0: not available; jobs are then kept apart only by path checks
    landlock_enforced: bool  # a confined program was started and really was refused
    seccomp: str  # "off" | "strict" | "filter" | "unknown"; "filter" is right
    no_new_privileges: bool
    capabilities: str  # effective set, hexadecimal; all zeros is right
    user_id: int
    read_only_root: bool
    internet: list[Probe]
    gateway: list[Probe]
    problems: list[str]
    checked_at: str


class Health(Model):
    status: Literal["ok"]
    running: int
    waiting: int
    free_bytes: int
    max_file_bytes: int  # of an upload, and of one file in an archive
    isolation: Isolation | None  # None until the first check finishes, a few seconds after start
