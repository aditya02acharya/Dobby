# Sandbox service: reference for its client

`http://sandbox:8070`. Every route except `/health` needs `Authorization: Bearer <token>`.
Requests and responses are JSON unless stated. The models are in `dobby_sandbox/models.py`; a
running service also serves them at `/openapi.json`. Unknown request fields are refused.

Job and run ids match `[A-Za-z0-9][A-Za-z0-9_-]{0,63}`. A job's workspace is created by the first
upload, listing or exec, and is removed by `DELETE /jobs/{job}` or after 72 unused hours, so the
caller must be able to upload its files again.

## Routes

| Method and path | Body | Answer |
|---|---|---|
| `GET /health` | | `Health`; `max_file_bytes` is the largest upload |
| `GET /jobs/{job}/files` | | `FileList` (up to 5000 files, with `sha256`); `truncated` when some are missing, because there are more or a program made them unreadable |
| `PUT /jobs/{job}/files/{path}` | raw bytes | `FileInfo`; replaces the file in one step |
| `GET /jobs/{job}/files/{path}` | | raw bytes |
| `DELETE /jobs/{job}/files/{path}` | | 204; a folder goes with its contents |
| `PUT /jobs/{job}/archives/{folder}` | the bytes of a zip | `ArchiveResult` (`files`, `total_bytes`); unpacks it as `folder`, in the place of whatever is there |
| `POST /jobs/{job}/exec` | `ExecRequest` | `ExecResult`, when the program has ended |
| `POST /jobs/{job}/exec/{run_id}/cancel` | | `CancelResult`, when every process is gone |
| `POST /jobs/{job}/render` | `RenderRequest` | `RenderResult` |
| `POST /jobs/{job}/recalculate` | `RecalculateRequest` | `RecalculateResult` |
| `POST /jobs/{job}/browse` | `BrowseRequest` | `BrowseResult` |
| `GET /jobs/{job}/results/{result_id}/{name}` | | raw bytes of a page, PDF, copy or screenshot |
| `DELETE /jobs/{job}` | | 204; ends its runs first |

The four `POST` routes answer when the work is done, which includes waiting for a free slot (3 at a
time by default). Set the HTTP read timeout well above `timeout_s`, or to none, and cancel instead.
**Hanging up also ends the run.**

An archive is refused whole, and the folder stays as it was, when it has an absolute path, `..`, a
link or a device, two entries of one name, a password, over 5000 entries, over 1 GB unpacked, or
more than 100 times its own size from 10 MB on. The bytes are counted while it is unpacked. Of the
permissions only "may be run" is kept.

## Running programs

```python
class ExecRequest:
    argv: list[str] | None      # exactly one of argv and shell
    shell: str | None           # run by bash
    stdin: str = ""
    timeout_s: float | None     # default 60, at most 900
    env: dict[str, str] = {}
    cwd: str = "."              # relative to the workspace
    run_id: str | None          # choose one to be able to cancel
    loopback: bool = False      # allow TCP on 127.0.0.1

class ExecResult:
    run_id: str
    exit_code: int | None       # negative: ended by that signal; None: cancelled before it started
    stdout: str; stderr: str    # each at most 200 kB: the start and the end are kept
    truncated: bool
    timed_out: bool; cancelled: bool; disk_full: bool  # also: it failed in a workspace that is full
    out_of_memory: bool         # this run failed while memory ran out in the sandbox
    too_many_processes: bool    # it was ended for having over 400 processes and threads at once
    duration_ms: int
    changed_files: list[ChangedFile]   # path, change: created | modified | deleted, size
    changes_left_out: int       # over 20,000 changes; files deep down in folders go first
    processes_left: int         # always 0 unless something is wrong
```

- A program that fails still answers 200. Only a program that cannot be started answers 422.
- To cancel, send a `run_id` with the exec and call `cancel`. It answers 404 while the exec has not
  arrived yet or after it has ended.
- When the program ends, everything it started in the background is ended too.
- `changed_files` compares the workspace before and after. Two runs of the same job at the same
  moment see each other's changes.

What the model should be told about the environment:

- Python 3.14 as `python`, with pandas, numpy, scipy, matplotlib, scikit-learn, statsmodels, sympy,
  networkx, duckdb, openpyxl, python-docx, python-pptx, pypdf, pdfplumber, pillow, lxml,
  beautifulsoup4, jinja2, markdown-it-py, requests, pyyaml, fastapi, uvicorn, pytest, ruff and
  playwright (Chromium). Also `node`, `git`, `zip`, `soffice`, `pdftotext`, `pdftoppm`.
- No internet and no package installation.
- Files are kept in the working directory only. **`/tmp` cannot be written: use `$TMPDIR`**, which is
  emptied after each run.
- Binding or connecting to a TCP port fails with "Permission denied" unless `loopback` is set. Only
  one loopback run happens at a time in the whole sandbox, so set it only for starting and testing a
  server.
- Do not put confidential text in `argv` or on command lines inside a script. Jobs running at the
  same moment can see each other's command lines, though not their scripts, files or environment.

## Inspecting deliverables

These run fixed programs, not the agent's. Their files go to a result directory that the job's own
programs cannot reach, so they are trustworthy evidence for a check. Results are removed after 6
hours: fetch what must be kept.

The input, though, is read from the workspace, where a program of the same job could swap it at that
moment. For a check, upload the stored version of the deliverable to a job id of its own.

```python
class ResultFile:  name: str; size: int; sha256: str

class RenderRequest:
    path: str
    format: "pages" = "pages"
    dpi: int = 110              # 40-300
    first_page: int = 1
    max_pages: int = 100        # up to 400
    timeout_s: float = 120
class RenderResult:
    result_id: str
    pdf: ResultFile
    pages: list[PageImage]      # ResultFile + number in the document, width, height
    page_count: int             # of the whole document
    engine: "libreoffice" | "chromium" | "pillow" | "original"
    notes: list[str]            # sentences to show: missing images, scaled sheets, pages left out
```

Accepted: docx docm dotx dotm doc odt rtf pptx pptm potx potm ppsx ppsm ppt odp xlsx xlsm xls ods
csv tsv, html htm, md markdown, txt log json yaml yml xml toml py sql, svg, png jpg jpeg gif webp bmp
tif tiff, pdf. A picture or a PDF is known by its first bytes, whatever its name says.

```python
class RecalculateRequest:
    path: str
    set: dict[str, str | float | int | bool | None] = {}   # {"Inputs!B2": 200, "'My Sheet'!A1": "=B1*2"}
    timeout_s: float = 120
class RecalculateResult:
    result_id: str
    file: ResultFile            # the changed copy, values included; the original is never touched
    inputs: list[InputCell]     # cell, before, after, was_formula
    formulas: list[FormulaCell] # cell, formula, before, after, changed, depends_on_set, error
    formula_count: int; error_count: int
    truncated: bool             # only the first 20,000 formulas are listed
```

- To confirm that dependants update: some formula must have `depends_on_set`, and the ones expected
  to move must be `changed`. If nothing depends on an input, the results were typed in.
- `changed` without `depends_on_set` means a volatile formula such as `RAND` or `NOW`, or a
  reference built from text (`INDIRECT`, `OFFSET`), which cannot be traced.
- Text is stored as text: give a date as its serial number (46023 for 2026-01-01) or as
  `=DATE(2026,1,1)`.
- The one sheet of a CSV file has the file's name: `prices.csv` → `prices!A2`.
- An empty `set` still recalculates everything. The copy then holds stored values, which files
  written by openpyxl lack, so it is also the way to make such a file readable by viewers.
- `error` is Excel's error text. LibreOffice 26.2 does the calculating; a function that only Excel
  has shows `#NAME?`. TRUE and FALSE as formula results come back as 1 and 0.

```python
class BrowseRequest:
    path: str                   # an HTML file
    root: str = "."             # folder served as http://localhost/
    steps: list[Step] = []      # do, target (Playwright selector), value
    viewports: list[Viewport]   # name, width, height; default desktop 1280x800 and phone 390x844
    color_scheme: "light" | "dark" = "light"
    reduced_motion: bool = False
    accessibility: bool = True
    view: "site" | "preview" | "file" = "site"
    policy: str = ""            # for "preview": the Content-Security-Policy it is sent with
    frame: str = ""             # for "preview": the `sandbox` attribute of its frame
    script: str = ""            # for "preview": runs in the page before its own scripts
    operate: bool = False       # try every control
    timeout_s: float = 90
class BrowseResult:
    result_id: str
    visits: list[Visit]         # one per viewport, each a fresh visit with every step
class Visit:
    viewport: Viewport; title: str; text: str
    screenshots: list[ResultFile]             # <viewport>-loaded, -step-<n>, -after-steps .png
    console: list[ConsoleMessage]             # level: error | warning | exception, text, location
    failed_requests: list[FailedRequest]      # url, kind, reason: offline | missing
    steps: list[StepResult]                   # index, do, ok, text, error, timed_out
    accessibility: list[AccessibilityFinding] # axe-core: rule, impact, help, count, examples
    accessibility_error: str                  # not empty: the check did not run
    overflows_sideways: bool
    broken_images: list[str]
    controls: list[ControlTried]              # name, selector, by: mouse | keyboard, error, changed
    controls_left: list[str]                  # names of those that could never be used
    controls_untried: list[str]               # there was no time for them, in one way at least
```

| `do` | `target` | `value` |
|---|---|---|
| `click` `hover` `check` `wait_for` `expect_visible` `expect_hidden` `read_text` | element | |
| `reload` | | |
| `expect_value` | element | `attribute=value` |
| `fill` `select` `press` `expect_text` | element (`press`: may be empty) | text, option, key, text |
| `goto` | | path under `root`, may have `?query` and `#fragment`; fails when there is no such page |
| `screenshot` | | |

`view` is how the page is opened. "site" serves `root` as a website. "preview" puts it into a frame
with the sandbox attribute `frame`, sent with `policy`, and runs `script` before the page's own code,
which is how Dobby's web app shows it. "file" opens it from disk. Nothing outside is reachable in any
of them. `expect_value` with an empty value, as in `checked=`, expects the attribute to be empty,
absent or false. A step with `hidden` acts by script on what is out of sight or covered, and is skipped when
its target is not there.

`operate` tries every control by mouse, and by keyboard at the widest size: at most 60 controls and
25 seconds each way, in up to three rounds, each on a fresh page. `error` is an uncaught fault or
something the policy stopped, or "The page stopped answering." for one that keeps the page busy for
15 seconds; the page is then ended and the others are left. `changed: false` means that nothing a
browser can see was different, apart from what moves by itself; that is no fault by itself.
`controls_left` names those that could not be used. On a phone the "mouse" is a finger.

Programs in the workspace find libraries for single-file pages with the command `inline-libs`:
without arguments it lists them, and `inline-libs page.html` replaces `<script src="shelf/chart.js">`
by the library. `<!-- record rain.json as rain -->` becomes the JSON file of that name beside the page,
in a block with the id `rain`. It ends with 1 when something is missing or would still be loaded from
elsewhere, and says what. What it writes is known by its hash (`sandbox/shelf/libraries.json`, and
`backend/dobby/deliverables/libraries.py`).

A failed `expect_*` is a finding and the steps go on. A failed action stops the rest, which are
marked "Not tried". `timed_out` marks a step that came to the end of its time while the page did not
answer, or although a person could do it now: that says nothing about the page. An element that is
not there, out of sight, covered or switched off is a finding, also when the step waited for it.
`reason: "offline"` is not a defect by itself: the page needs the internet, and the sandbox could
not check that part.

## Errors

`{"error": {"code", "message", "detail"}}`. The message is written for people and for the model.

| Status | Code | Meaning |
|---|---|---|
| 401 | `unauthorized` | Token missing or wrong |
| 400, 422 | `bad_request`, `invalid_request` | The request itself is wrong |
| 403 | `path_not_allowed` | Outside the workspace, through a link, or closed by its permissions |
| 404 | `not_found` | No such file, job or run |
| 409 | `conflict` | The run id is in use, or a folder is in the way |
| 413 | `too_large` | File over 256 MB (a setting), workspace over 2 GB, or an archive that unpacks to too much. `exec` still runs then, but no file can grow, so that a program can delete what is not needed |
| 422 | `could_not_process` | Broken or unsupported file, wrong cell, time limit; `detail.log` has more |
| 503 | `not_started` | The browser of the sandbox did not start, which says nothing about the file |
| 507 | `no_space` | The volume is almost full |
| 500 | `internal_error` | A defect in the sandbox; its log has the details |

## Isolation report

`GET /health` → `isolation` is null for the first seconds and while it cannot be examined. It is
measured hourly by trying to get out: `landlock_abi`, `landlock_enforced`, `seccomp`, `no_new_privileges`, `capabilities`, `user_id`,
`read_only_root`, `internet` and `gateway` (lists of `target`, `reached`, `detail`) and `problems`,
sentences that can be shown as they are. An empty `problems` means everything held. For
`SystemStatus.isolation`: `container+landlock` when `landlock_enforced`, otherwise `container`.
