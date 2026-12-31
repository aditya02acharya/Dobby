import { readFileSync } from "node:fs";
import { join } from "node:path";
import type { Attention, Check, Deliverable, DeliverableContent, JobDetail } from "../../src/api/contract.ts";
import type { JobFixture } from "../build.ts";
import { content, nothingToDigest } from "../build.ts";
import { moved, STORY_NOW } from "../clock.ts";
import { changed } from "./results.ts";

// Where a job stands: fourteen moments of jobs that nobody drew by hand, from the records that a
// server kept of them, and moments that those lack, each made from one of them with as little as it takes.

interface Recorded {
  about: string;
  /** When the record was taken. The story is moved so that this is now. */
  now: string;
  live: { kind: "draft" | "activity"; text?: string; deliverable_id?: string }[];
  texts: (Pick<DeliverableContent, "deliverable_id" | "version" | "media_type" | "text"> & Partial<Pick<DeliverableContent, "sheet">>)[];
  detail: JobDetail;
}

function recorded(name: string): JobFixture {
  const taken = JSON.parse(readFileSync(join(import.meta.dirname, "standing", `${name}.json`), "utf8")) as Recorded;
  const { live, texts, detail } = moved(taken, Date.parse(STORY_NOW) - Date.parse(taken.now));
  const draft = live.find(({ kind }) => kind === "draft");
  return {
    detail,
    contents: texts.map(({ deliverable_id: file, version, text, ...more }) => content(file, version, text, more)),
    ...(draft?.text && draft.deliverable_id && { drafting: { deliverableId: draft.deliverable_id, text: draft.text } }),
  };
}

const ago = (minutes: number): string => new Date(Date.parse(STORY_NOW) - minutes * 60_000).toISOString().replace(".000", "");
const WRITER = "gw_house/heron-large";

/** The same job at another moment. */
const but = ({ detail, ...rest }: JobFixture, id: string, title: string, more: Partial<JobDetail>): JobFixture => ({ ...rest, detail: { ...detail, id: `job_${id}`, title, ...more } });

const [codeRepair, fourteen, corrected, given, later, letter, research, oneLine, asks, away, paused, picture, second, stuck] = [
  "code-repair", "fourteen-lines", "just-corrected", "just-given", "later-round", "letter-waits", "long-research", "one-line", "asks-while-it-works", "model-away", "paused", "picture", "second-repair", "stuck",
].map(recorded) as [JobFixture, JobFixture, JobFixture, JobFixture, JobFixture, JobFixture, JobFixture, JobFixture, JobFixture, JobFixture, JobFixture, JobFixture, JobFixture, JobFixture];

codeRepair.changes = {
  [codeRepair.detail.deliverables[0]!.id]: { against: "hours_export.py", files: [changed("hours_export.py", "def local(utc, zone):\n    return utc + timedelta(hours=1)\n", codeRepair.contents[0]!.text!)], shortened: false },
};

/** The fourteen as they were recorded, by what they show. */
export const moments = { codeRepair, fourteen, corrected, given, later, letter, research, oneLine, asks, away, paused, picture, second, stuck };

const unmade = (checks: readonly Check[]): Check[] => checks.map((check) => ({ ...check, status: "not_run", summary: "", ran_at: null, proofs: [], was: null }));

/** One file that is made for the first time, with what comes over the stream meanwhile. */
function first(id: string, title: string, file: Partial<Deliverable>, drafting = ""): JobFixture {
  const [made] = codeRepair.detail.deliverables;
  const nothing: Deliverable = { ...made!, base: null, repairs: false, ...file, current_version: 0, versions: [] };
  return {
    ...but(codeRepair, id, title, { deliverables: [nothing], checks: unmade(codeRepair.detail.checks) }),
    contents: [],
    ...(drafting && { drafting: { deliverableId: nothing.id, text: drafting } }),
  };
}

const office = "application/vnd.openxmlformats-officedocument";
const limited = { working_seconds: 14_400, working_limit_seconds: 14_400 };

/** Moments that no record holds: each kind of file in the making, and everything that a job can wait for. */
export const made = {
  workbook: first("newworkbook", "Hours by month", { kind: "spreadsheet", title: "Hours by month", filename: "hours.xlsx", media_type: `${office}.spreadsheetml.sheet` }),
  slides: first("newslides", "Slides for the crew meeting", { kind: "slides", title: "Slides", filename: "crew.pptx", media_type: `${office}.presentationml.presentation` }, "# Three shifts were missing"),
  page: first("newpage", "A page to look up shifts", { kind: "interactive", title: "Shifts", filename: "shifts.html", media_type: "text/html" }, "<!doctype html><title>Shifts</title><style>body { margin: 0 }"),
  drawing: first("newpicture", "A picture of the shifts", { kind: "design", title: "Shifts", filename: "shifts.svg", media_type: "image/svg+xml" }, "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 400"),
  code: first("newcode", "A program that adds up shifts", { title: "Adding up shifts", filename: "shifts.py" }, "def total(shifts):\n    return sum("),
  pictureAgain: {
    ...but(picture, "pictureagain", "Descaling, drawn again", { phase: "work", checks: picture.detail.checks.map((check) => ({ ...check, status: "stale", was: check.status })) }),
    drafting: { deliverableId: picture.detail.deliverables[0]!.id, text: "<svg xmlns='http://www.w3.org/2000/svg'><rect" },
  },
  money: but(second, "moneyout", "Nitrat 2026, the money is used up", { status: "waiting", activity: "Waiting for more money", spend: { ...second.detail.spend, spent_usd: "25", limit_usd: "25" }, checks: second.detail.checks.map((check): Check => (check.status !== "running" ? check : check.clause_id === null ? { ...check, status: "not_run" } : { ...check, status: "failed", summary: "Well 3 has no figure for March." })) }),
  time: but(later, "timeout", "Suppliers of flour, the time is used up", { status: "waiting", activity: "Waiting for more time", time: { ...later.detail.time, ...limited } }),
  day: but(stuck, "dayout", "Prices by month, the day is used up", { status: "waiting", activity: "Waiting for tomorrow", stall: null }),
  model: but(away, "modelgone", "The comparison waits for a model", { status: "waiting", activity: "Waiting for a model", away: null, model: WRITER }),
  awayLong: but(away, "modelaway", "The comparison, 45 minutes without a model", { model: WRITER, away: { with: "model", since: ago(45), tries_again_at: ago(-9) } }),
  sandboxLong: but(codeRepair, "sandboxaway", "The export, 40 minutes without a sandbox", { status: "queued", away: { with: "sandbox", since: ago(40), tries_again_at: ago(-4) } }),
  sandboxShort: but(codeRepair, "sandboxblink", "The export, a minute without a sandbox", { status: "queued", away: { with: "sandbox", since: ago(1), tries_again_at: ago(-2) } }),
  faults: but(stuck, "faults", "Prices by month, after five faults", { status: "paused", activity: "Something went wrong inside Dobby. It was tried 5 times, so the job is paused. Nothing that was found is lost. Resume to try again.", stall: null }),
  /** The letter of `letter`, once it was sent and everything has been checked. */
  letterEnds: ended(letter),
};

function ended(work: JobFixture): JobFixture {
  const { detail } = work;
  const finished = ago(0);
  const passed = detail.checks.map((check): Check => ({ ...check, status: "passed", ran_at: finished }));
  return but(work, "letterends", detail.title, {
    status: "complete",
    activity: "",
    headline: "The letter was sent.",
    finished_at: finished,
    needs: 0,
    checks: passed,
    questions: detail.questions.map((each) => ({ ...each, agreed: true })),
    actions: detail.actions.map((each) => ({ ...each, status: "confirmed", decided_by: detail.requested_by, decided_at: finished })),
    if_stopped_now: null,
    outcome: { ...detail.if_stopped_now!, status: "complete", headline: "The letter was sent.", gaps: [], digest: { ...nothingToDigest, came_of_it: "The lease ends on 30 June 2027." }, decided_at: finished, sent: detail.actions.map(({ id }) => id) },
  });
}

export const standingJobs: readonly JobFixture[] = [...Object.values(moments), ...Object.values(made)];

/** What the desk asks about a job, as `jobs/attention.py` finds it. */
export function attentionOf(detail: JobDetail): Attention[] {
  const item = (more: Partial<Attention> & Pick<Attention, "id" | "kind" | "text">): Attention => ({ job_id: detail.id, job_title: detail.title, detail: "", may_answer: true, since: detail.updated_at, question: null, action: null, suggested_limit_usd: null, ...more });
  const whole = (kind: string, text: string, more: Partial<Attention> = {}) => item({ id: `${detail.id}:${kind}`, kind, text, ...more });
  const { status, away: gone } = detail;
  if (detail.outcome) return [];
  const own = [
    ...detail.questions.filter(({ asked, answer, agreed }) => asked && answer === null && !agreed).map((question) => item({ id: question.id, kind: "question", text: question.text, detail: question.why, since: question.asked_at, question })),
    ...detail.actions.filter((action) => action.status === "proposed").map((action) => item({ id: action.id, kind: "approval", text: action.title, detail: action.reason, since: action.proposed_at, action })),
  ];
  if (status === "waiting" && detail.activity === "Waiting for a model") own.push(whole("model", "Which model should go on with it?", { detail: "Heron Large was taken off this gateway." }));
  if (status === "waiting" && detail.activity === "Waiting for tomorrow") own.push(whole("day_limit", "Wait until tomorrow, or let it finish?", { detail: "The limit of $120 a day for everybody is used up." }));
  if (status === "waiting" && /more (money|time)/.test(detail.activity)) own.push(whole("limit", "Give it more, or let it finish?", { detail: detail.activity.includes("money") ? "The budget for this job is used up." : "The permitted working time is used up.", ...(detail.activity.includes("money") && { suggested_limit_usd: "38" }) }));
  if (status === "paused" && detail.activity.includes("so the job is paused")) own.push(whole("fault", "Dobby stopped this job after five faults.", { detail: "The database refused what it was given." }));
  if (gone && Date.parse(STORY_NOW) - Date.parse(gone.since) >= 30 * 60_000) own.push(whole(gone.with === "model" ? "outage" : "away", `${gone.with === "model" ? "Heron Large" : "The sandbox"} has not answered for a while. Dobby goes on trying.`, { since: gone.since }));
  return own.toSorted((one, other) => one.since.localeCompare(other.since));
}
