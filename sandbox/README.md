# Sandbox

Runs the agent's code and opens its deliverables (LibreOffice, Chromium) in a container with no
internet and no secrets. The HTTP interface is described in [CLIENT.md](CLIENT.md).

```
dobby_sandbox/   the service
  api.py app.py service.py       routes, start-up, shared state
  runner.py launcher.py          one confined run: turn, limits, ending every process
  confinement.py                 what a program may reach
  landlock.py socket_filter.py   how the kernel is told
  inspection.py                  render, recalculate, browse
  workspace.py tree.py           files of a job, safe against planted links
  archives.py                    unpacking a zip, and which ones are refused
  isolation.py                   tries to get out and reports what it finds
workers/         fixed programs that inspect deliverables; run confined, like any other
shelf/           libraries for single-file pages, pinned by hash, and the command `inline-libs`
  page/          Dobby's own: `dobby.js` and `dobby.css`, made into one file each by `bundle.mjs`
modules/         Dobby's own Python for the agent's code, imported by name; each folder is a package
  dobby_page/    writes a page that reacts, from HTML and one Python function
  dobby_draw/    finishes a picture that is written as SVG
  dobby_check/   reads back what was made, and looks at a finished page
fonts/           stand-ins for Office fonts, and fonts for posters, pinned by hash in `display.toml`
```

## Settings

`DOBBY_SANDBOX_TOKEN`, or `DOBBY_SANDBOX_TOKEN_FILE`: a file that is created with a random token when
it is missing, for a volume shared with the worker. Optional: `DOBBY_SANDBOX_` + `CONCURRENCY` (3),
`MAX_TIMEOUT_S` (900), `MAX_FILE_MB` (256), `MAX_JOB_MB` (2048), `MIN_FREE_MB` (512),
`MIN_FREE_FILES` (100000), `MAX_PROCESSES` (400), `WORKSPACE_TTL_HOURS` (72), `PORT` (8070),
`WORKSPACES` (`/workspaces`).

`MAX_PROCESSES` is for one run, with its threads, and a run that has more is ended. `pids_limit`, which
the kernel holds for the whole container, has to be more than `CONCURRENCY` times that. The service
counts by itself because the kernel's own limit for a user, `RLIMIT_NPROC`, is shared by every container
on the machine: with it, two sandboxes stopped each other's browsers.

## Running it

The restrictions are part of the design. Copy them from `compose.test.yaml`: internal network with
`gateway_mode_ipv4: isolated`, `init`, `read_only`, `/tmp` as a small tmpfs, all capabilities dropped,
`no-new-privileges`, `pids_limit`, `mem_limit`, and `/workspaces` as the only large volume. Nothing on
its network may listen except the sandbox.

How jobs are kept apart: every run is confined by Landlock to its own workspace. Without Landlock (a
kernel older than Docker Desktop 4.60's) the container still holds, but jobs that run at the same
moment could read each other's files; `/health` says so. They could
then also read the token, and with it reach other jobs through this interface, so give the token no
other use.

What Landlock does not cover, even when it is on:

- **Command lines** of other running programs can be read.
- **Unix sockets** can be connected to. LibreOffice opens two in `/tmp`. The workers remove theirs as
  soon as they are connected and refuse to go on when somebody else is too, but a hostile program
  running at the moment of start-up (about a second) could still send a command and leave again. A
  LibreOffice started by a job's own code stays reachable while it runs.
- **`chmod`** works on any folder, as all programs have the service's user id. The service reopens its
  folders before each use, so this can disturb a neighbour but not lock the sandbox.
- **UDP and Multipath TCP** escape its rules, so `socket_filter.py` leaves programs ordinary TCP only.

## The shelf

A page is ordinary HTML that asks for `shelf/dobby.js` and `shelf/dobby.css`. They read a few attributes
and give it values that a person can change, sources, a map, charts, a sheet for paper, and the ways out
of the sealed frame. All its classes begin with `dobby-`, so a page can name its own as it likes. Its few
words are in nine languages (`page/phrases.json`), and stay English in any other until the page brings them.
`page/main.ts` lists what a script of a page may use. A part that cannot be drawn
is left out and named in `dobby.faults`, and the rest of the page stands.

```bash
cd shelf && npm ci && npm run check      # types, and what needs no browser
npm run test:frame                       # in Chromium, in the frame and under the policy of the product
```

`npx playwright-core install chromium-headless-shell` gets the browser. After a change to `page/`, the
tests name the new hash. It belongs into `libraries.json` and into
`backend/dobby/deliverables/libraries.py`, and the image has to be built again.

## Making things

Everything is made by Python, without a picture model and without the internet. The group `agent` in
`pyproject.toml` is what the agent's code can import. Beside tables, documents and charts it has:

| For | Libraries |
|---|---|
| Shapes, maps, distances | shapely, pyproj, pyshp, mapbox-vector-tile; ways on foot with networkx |
| Solids to print | trimesh, with manifold3d and mapbox-earcut behind it |
| Notes and sound | verovio, soundfile |
| Calendars, codes to scan | icalendar, zxing-cpp |

pyproj is the largest (34 MB). It stays because a file in a national grid that is turned by a guessed
formula lands beside the truth, and nobody is told.

**`dobby_page`** has one function, `page()`. It reads the fields out of the HTML, calls an ordinary
Python function for every combination of their values (3,000 at most) and puts the results into the page,
which only looks them up. So nobody writes JavaScript, and page and Python cannot disagree. What would
mislead is refused in a sentence while the page is written: NaN, a result that is not returned, a field
that begins or ends between its steps, decimals that the page would cut off, a whole number that a
browser would round. The shelf keeps to the same steps: a figure that is typed or comes from the address
of a page goes to the nearest one, and a chart over a field names only values that were worked out. A
number field can be empty at the start, and anybody can empty it: `work()` then gets `None`, and also for a
figure that the field cannot have. A `work()` that cannot take it is refused with a sentence on what to do.

**`dobby_draw`** sets words as large as their box allows, saves SVG as PNG, JPEG, WebP, PDF or a short
film, and prints what to mend: words that are cut off, covered, faint, too small for a phone, or in a font
that is not there or lacks some of their letters. A picture for paper, up to A2, is printed at its real
size and may have small words. What the picture shows is left to whoever draws it.

**`dobby_check`** finds what other programs pass over without a word: a path in an SVG that a browser
draws only in part, bars that do not add up, a solid that is open or inside out, a code that cannot be
scanned. `page()` looks through the drawings in its HTML by itself. `python -m dobby_check.pages page.html`
opens a finished page at 1440 and at 390 wide, tries its values, prints `dobby.faults` with the values at
which each was seen, and saves pictures. A sheet for paper it prints as well, with a picture of each side. It
leaves the page open for 20 minutes, and a line with a time that has to go on and stands still is a fault.
So is a script that leaves for another address although nobody pressed anything.
What only the maker can decide it says as `LOOK AT`: fields whose result is out of sight on a phone, a page
to fill in that no single press empties, a class that the shelf gives to its own parts, and words of the shelf
that are not in the language of the page. The interface's `/browse` is for the product and its checks: it
tries steps and controls, and knows nothing of the shelf.

A new module of our own is a folder in `modules/`. The image takes all of them, and their tests are in
`tests/unit`, or in `tests/image` if they need the browser and the fonts of the image. The licences are
listed in [docs/LICENCES.md](../docs/LICENCES.md).

## Tests

```bash
uv sync --all-groups && uv run pytest && uv run ty check
docker build -t dobby-sandbox .
docker compose -f compose.test.yaml run --rm tests      # the image, under production restrictions
docker compose -f compose.test.yaml down -v
```
