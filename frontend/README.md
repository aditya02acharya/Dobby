# Dobby web app

React, TypeScript and plain CSS modules. The look is "Proof sheet": read `../docs/DESIGN.md`, and above all its
"Decisions after review", before drawing anything.

## Start

```
npm install
npm run dev:fixtures     # http://localhost:5173, with made-up answers and no backend
npm run dev              # the same, with /api from a backend on port 8000
```

| Command | What it does |
|---|---|
| `npm run check` | Types, lint, unit tests and a build |
| `npm run test:e2e` | Playwright against a built app with fixtures. Set `E2E_PORT` when someone else is testing too |
| `npm run test:real` | Playwright against a running stack. See [Against a real stack](#against-a-real-stack) |
| `npm run shots -- --path /archive --base http://127.0.0.1:5173 --out /tmp/shots` | Pictures at 1440 and 390 wide, light and dark. `--full` takes the whole page |
| `npm run codegen` | Writes `src/api/contract.ts` and `fixtures/presets.ts` from the backend. Needs `uv` |
| `npm run check:api` | Fails when a generated file is out of date, or the web app calls a route that the backend does not have |

`/fixtures/specimen.html` on the fixture server shows every mark and control in every state.

## Structure

```
src/app/          routes, search params, the shell, titles, theme
src/views/        one folder for each page, loaded when it is opened
src/components/   marks (Stamp, Patches …) and controls (Button, Field, Popover …)
src/api/          typed client, query keys and one hook for each resource
src/events/       the one event stream, what it refreshes, and text while it is being written
src/lib/          words, times, money and what speaks and what is silent (`speaks.ts`)
src/lib/manuscript/  Markdown to marked-up text
src/styles/       fonts, tokens and base styles
fixtures/         the fixture server. Never part of a build
tools/codegen/    a package of its own, because it needs an older TypeScript
```

Imports from `src` start with `@/`.

## Add or replace a view

The routes exist already, in `src/app/routes.tsx`. A view exports a component with the name that the route loads:

```tsx
import { getRouteApi } from "@tanstack/react-router";
import { useJob } from "@/api/jobs";
import { useTitle } from "@/app/title";
import { Loaded } from "@/components/Loaded";

const route = getRouteApi("/shell/jobs/$id"); // "/shell" is the frame. Only "/sign-in" does without it

export function JobView() {
  const { id } = route.useParams();
  const { claim } = route.useSearch(); // typed in src/app/search.ts
  const navigate = route.useNavigate();
  const job = useJob(id);
  useTitle(job.data?.title ?? "Job");
  return <Loaded query={job} reading="Reading the job">{(detail) => …}</Loaded>;
}
```

- What is selected or open belongs in the address, so that a link shows the same thing. Change it with
  `navigate({ search: (old) => ({ ...old, claim: 4 }), replace: true })`.
- An ordinary page is `<Page><PageHead title=…/><Section title=…>`. It has exactly one `h1`.
- A route with `staticData: { fillsWindow: true }` gets a window that does not scroll, with a `main` that takes what is
  left under the top line. Its parts scroll by themselves. At 960px and below, every page scrolls as usual.
- A page with a blank brief on it puts `data-new-job-line` on the first line. The `N` key then goes there.
  Each person can switch the key off in the menu under their name.
- `e2e/routes.spec.ts` lists every address and runs axe on it in both themes. Add a new address there.

## Data

- Hooks return TanStack Query results. `<Loaded>` shows the data, or why there is none. A view of one job uses
  `<LoadedJob>`, which shows an ordinary page when the job is not there.
- Any event about a job refreshes everything about that job and the desk. Views never poll and never refetch by hand.
  Only the desk is read again every 30 seconds, because a worker that has stopped cannot send an event.
  A request that is on its way is not cancelled by the next event: it finishes, and is then sent once more, at most
  every two seconds.
- `useTrace(id)` is the whole record of a job. When it is read again, only what happened since is asked for.
- After an outage of the event stream everything on the page is read again, and after the database was replaced
  everything starts anew.
- A file that may still be in the making is offered with `<DownloadLink>`, which waits for it and says why there is none.
- An earlier round (`?round=2`) is a `JobDetail` too, put together by `asItWas()`, so every part of the view draws it as it
  draws the job of now. `earlier` in `useProof()` says that it is one, and `mayAct` is false there.
- `useLiveText(jobId)` is the text being written now. It is unsaved and unchecked, so it is drawn in pencil:
  `<Manuscript text={live.text} drafting />`. `useLive` has the rest.
- Commands go through `useSendCommand(jobId)`, and `useLedger(jobId, job.commands)` lists them with those still on
  their way. "Received" appears only once the server has stored the command.
- A secret lives in the form until the server has stored it, and nowhere else. `useProvider` drops it then, and mutations
  that carry one are not kept in the cache. The parts of the provider form are in `src/views/setup/gateways/`, and the
  first page uses the same ones.
- A failed request is an `ApiError` whose `message` can be shown as it is. Put `<Problem error={…} />`
  where the person acted, and `<Said>` for what came of it. There are no toasts.
- `code === "conflict"` means that something changed meanwhile. Keep what the person wrote.

## Marks

| To show | Use |
|---|---|
| A web or email address | `<Address>`, so that a long one breaks after a slash or a dot |
| The outcome of a job | `<Stamp job={job} />`. It is a word and opens nothing |
| How a line of the brief stands | `useLines()`, and `<StandMark state quiet />` where its word stands beside it. What each state means is in `views/job/brief/standing.ts` |
| The line under the title | `headlineOf()` in `views/job/headline.ts` while a job has not ended, `lineOf()` in `digest/standing.ts` afterwards |
| Checks | `<PatchFor status=…/>` beside its words |
| What is wrong with a statement or a check | `speaks(claim)` or nothing: silence means that it is as it should be |
| A question with ready answers | `<Ask ask waitsFor onAnswer />`, on the job and on the desk. It knows nothing of the job, so the caller sends the answer |
| What an ended job asks, lights and lists | `useDeciding()` in `views/job/digest/`, the one state that the block above the work, the marks in it and the right column share |
| A place in the work | A key from `placesIn(digest, file)` on the element as `data-spot`, with its look from `useDeciding().looks`. `show(key, spot)` opens the file and brings the place into view |
| Why something is so | A search param (`claim`, `check`, `why`). The *Why* column does the rest |
| Text with claims | `<Manuscript text marks claims currentClaim onClaim pictureAddress />`. Find a claim with `[data-claim~="4"]` |
| Words to send | `Manuscript` does this: a ```` ```copy ```` block has a button that takes just them |
| What somebody does first with a file | `<Taking>` in `views/job/bench/Tools.tsx`, from `Deliverable.used` |
| Charts in a text | `Manuscript` does this: ```` ```chart ```` data becomes a table with a bar for each number. The real chart is on the rendered pages |
| What will leave | `<Sheet crop="proposed">`. Crop marks go round the exact content and nothing else |
| Limits | `<LimitsSentence value onChange defaults organisation />` |
| An area to write in | `<WritingArea>`. A plain `<textarea>` with a `value` loses the browser's own undo |
| A field for words | `<HandingField place value onChange>` wherever somebody may paste. A long text becomes a file under it. Send `asMaterials(itemsAt(place), words)` with the words, after `await hand.arrived()` |
| What is handed over | `<MaterialList>` for what is still to be sent, `<Opened>` for what is in a file, `<UseBlank>` for what it is for |

Colours have one meaning each. Blue (`--pencil-…`) is what the agent supplied and nobody has confirmed, `--ink` is the
person's own, `--fail` is a failed check. A selection is neutral. A mark never stands without words.

Text in a deliverable or a source is a stranger's. Draw it with `Manuscript`, or as plain text. Pages of HTML that Dobby
made go into `<iframe sandbox="allow-scripts">` with an address from `siteUrl()`.

The content security policy in `Caddyfile` allows no inline scripts or styles. `style={…}` in React is fine;
`<style>`, `style` attributes in HTML strings and `eval` are not.

## Fixtures

Each browser gets a world of its own, which starts again at `/__scenario/<name>?to=/path`:

`usual`, `quiet` (set up, nothing asked yet), `first-run`, `demo`, `signed-out` (the passcode is `let me in`),
`offline` (no event stream), `decisions` (every kind of question on the desk), `viewer` (somebody who may only look),
`company` (gateways signed in to with Microsoft Entra ID, one of them failing), `approvals` (an action of every kind and in every state, all in `job_outside`), `forms` (small questions with an answer in each form, and a job whose files are used elsewhere:
`fixtures/jobs/forms.ts`), `ended` (six jobs that ended, with what each asks
of a person: `fixtures/jobs/digest.ts`), `held-out` (eleven more endings, written down before that page was planned:
`fixtures/jobs/held-out.ts`), `standing` (jobs before their end, from the records of fourteen real ones, and
whatever else a job can be making or waiting for: `fixtures/jobs/standing.ts`), `courses` (seven jobs for How it went: many rounds, much said, long waits, a workbook, slides and a
picture: `fixtures/jobs/courses.ts`), `broken` (the worker and the sandbox stopped).

The story takes place at 10:40 UTC on 30 December 2026. Times are moved so that this is now, except with `&clock=fixed`,
which tests use with a fixed clock in the browser. Changes work: decide on an action, and the desk follows.

| Job | Shows |
|---|---|
| `job_depot` | Writing, a failed check, an assumption, every state of a claim, two files, sources that disagree |
| `job_handbook` | A brief of 23 clauses, in its checks |
| `job_survey` | Learning nothing new |
| `job_tyres`, `job_queued` | Paused, and not started |
| `job_letters` | An approval that replaces an earlier one |
| `job_fire_doors` | An action that may or may not have happened |
| `job_stocktake` | A limit that is nearly spent |
| `job_tickets` | Finished after 41 rounds, with too much said and a wording that a person fixed |
| `job_roof` | Partial, with seven gaps, in German |
| `job_timetable` | Partial, with two gaps and a waived check |
| `job_lease` | A direct answer, complete |
| `job_slides`, `job_website` | Slides, and a website to preview |
| `job_long` | About 60 pages with 150 claims, to see that the page stays quick |
| `job_fares` | Material for each use: a paste, a look, a PDF with gaps, rules and a project with hidden secrets |
| `job_chargers` | Its third round, with two assistants at work, a line that later words change, an instruction the brief covers and one that was withdrawn |
| `job_repair` | A corrected program and a project: code, what changed, a test table |
| `job_lesson` | An interactive page with questions, to point at |
| `job_board` | Slides after the look of an example, with a file read in part |
| `job_shelters` | Complete, with everything a finished job may have to say |
| `job_permits` | Partial: a changed Word file, and one missing package that leaves three checks open |
| `job_flat` | A choice of four flats: change how much the way to work counts, and the text no longer agrees |
| `job_blocked`, `job_cancelled` | The other ways to end |

To add a state, write a job with the builders in `fixtures/build.ts` and list it in `fixtures/jobs/index.ts`. Counts on
its card are worked out from its records. Names of models, people and companies are invented.

## Against a real stack

`e2e-real/` goes through a person's day on the real API, worker and sandbox: first run, a question, a
larger job with approvals, files, replay, standing work, learning, a connected system and people. A
scripted model answers (`e2e-real/stack/walkthrough.py`), so that every page is known in advance.
From the root of the repository, as a project of its own that holds nothing else:

```sh
export COMPOSE_FILE=compose.yaml:frontend/e2e-real/compose.yaml COMPOSE_PROJECT_NAME=dobby-e2e
DOBBY_GATEWAY_PRESET=demo DOBBY_PORT=8099 docker compose --profile demo up --build --detach --wait
cd frontend && DOBBY_URL=http://127.0.0.1:8099 npm run test:real
```

Every file builds on the ones before it, and the last sets a passcode. Before going through the day
again, start from nothing with `docker compose --profile demo down --volumes`. Without
`DOBBY_GATEWAY_PRESET` the day begins at the first-run page. At the end, `look.spec.ts` checks every
page in both sizes and both modes, and takes pictures of them when `DOBBY_SHOTS` names a folder.

## Image

`docker build .` makes static files behind Caddy on port 8080, which passes `/api` to `api:8000` (`DOBBY_API` changes
that). It runs without root, capabilities or a writable disk.
