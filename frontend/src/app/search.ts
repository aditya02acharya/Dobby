import type { JobStatus } from "@/api/contract";

// Search params come from the address bar, so each value is checked. Anything unusable is dropped,
// never an error: an old link should still open the page.

type Raw = Record<string, unknown>;

/** The router reads `?clause=5` as a number, so ids have to be turned back into text. */
function text(value: unknown): string | undefined {
  if (typeof value === "string") return value === "" ? undefined : value;
  return typeof value === "number" ? String(value) : undefined;
}

function whole(value: unknown): number | undefined {
  const number = typeof value === "string" ? Number(value) : value;
  return typeof number === "number" && Number.isInteger(number) && number >= 0 ? number : undefined;
}

function oneOf<T extends string>(allowed: readonly T[], value: unknown): T | undefined {
  return allowed.find((each) => each === value);
}

/** Leaves out what is missing, so that addresses stay short. */
function present<T extends Raw>(search: T): { [K in keyof T]?: Exclude<T[K], undefined> } {
  return Object.fromEntries(Object.entries(search).filter(([, value]) => value !== undefined)) as never;
}

const JOB_PANELS = ["brief", "evidence", "limits", "instruct"] as const;
export type JobPanel = (typeof JOB_PANELS)[number];

export interface JobSearch {
  /** Id of the deliverable on the sheet. Without it, the first one. */
  deliverable?: string;
  /** Id of a choice that is on the sheet in place of a deliverable. */
  choice?: string;
  /** Without it, the current version. */
  version?: number;
  /** An earlier version to compare with. 0 is what the job was given to change. */
  compare?: number;
  /** An earlier round to look at, as it was when it ended. Without it, the job as it is. */
  round?: number;
  /** Id of the selected clause. */
  clause?: string;
  /** Number of the claim whose evidence is open. */
  claim?: number;
  /** Id of the check whose proof is open. */
  check?: string;
  /** Something else that *Why* explains: a point "p2", an action or a limit, as `GET /jobs/{id}/why/{ref}` names it. */
  why?: string;
  /** Id of a source opened to read in full. */
  source?: string;
  /** Page, slide or sheet being looked at, from 1. */
  page?: number;
  /** Which way to show a file that has several. Without it, whichever suits its kind. */
  view?: "text" | "pages" | "code" | "site";
  /** A file inside a project, by its path. */
  file?: string;
  /** On a phone: which margin covers the lower part of the sheet. */
  panel?: JobPanel;
}

export const jobSearch = (raw: Raw): JobSearch =>
  present({
    deliverable: text(raw["deliverable"]),
    choice: text(raw["choice"]),
    version: whole(raw["version"]),
    compare: whole(raw["compare"]),
    round: whole(raw["round"]),
    clause: text(raw["clause"]),
    claim: whole(raw["claim"]),
    check: text(raw["check"]),
    why: text(raw["why"]),
    source: text(raw["source"]),
    page: whole(raw["page"]),
    view: oneOf(["text", "pages", "code", "site"] as const, raw["view"]),
    file: text(raw["file"]),
    panel: oneOf(JOB_PANELS, raw["panel"]),
  });

const APPROVAL_PANELS = ["terms", "changes", "decide"] as const;
export type ApprovalPanel = (typeof APPROVAL_PANELS)[number];

export interface ApprovalSearch {
  /** `sent` is the content exactly as it would leave, in crop marks. `changes` compares it with the last one. */
  view?: "sent" | "changes";
  panel?: ApprovalPanel;
}

export const approvalSearch = (raw: Raw): ApprovalSearch =>
  present({ view: oneOf(["sent", "changes"] as const, raw["view"]), panel: oneOf(APPROVAL_PANELS, raw["panel"]) });

export interface ReplaySearch {
  /** Number of the event being looked at. */
  at?: number;
}

export const replaySearch = (raw: Raw): ReplaySearch => present({ at: whole(raw["at"]) });

const STATUSES: readonly JobStatus[] = [
  "queued",
  "running",
  "waiting",
  "paused",
  "complete",
  "partial",
  "blocked",
  "cancelled",
];

export interface ArchiveSearch {
  q?: string;
  status?: JobStatus;
  /** Id of the standing work whose runs to list. */
  standing?: string;
}

export const archiveSearch = (raw: Raw): ArchiveSearch =>
  present({ q: text(raw["q"]), status: oneOf(STATUSES, raw["status"]), standing: text(raw["standing"]) });

export interface NewJobSearch {
  /** Id of a job whose request to start from. */
  from?: string;
  /** Open with the schedule, for "Start later, or repeat". */
  repeat?: boolean;
}

export const newJobSearch = (raw: Raw): NewJobSearch =>
  present({ from: text(raw["from"]), repeat: raw["repeat"] === true ? true : undefined });

export interface StandingSearch {
  /** Id of the standing work that is open. */
  work?: string;
}

export const standingSearch = (raw: Raw): StandingSearch => present({ work: text(raw["work"]) });

const SETUP_PARTS = ["gateways", "models", "record", "prompts", "limits", "kept", "people", "connections", "system"] as const;
export type SetupPart = (typeof SETUP_PARTS)[number];

export interface SetupSearch {
  part?: SetupPart;
  /** Reference of the model that is open, "gateway_id/model_id". */
  model?: string;
  /** Name of the prompt that is open. */
  prompt?: string;
  q?: string;
}

export const setupSearch = (raw: Raw): SetupSearch =>
  present({ part: oneOf(SETUP_PARTS, raw["part"]), model: text(raw["model"]), prompt: text(raw["prompt"]), q: text(raw["q"]) });

/** What stood under `/learning` is part of the setup, and old links still open it. */
export function learningMoved(raw: Raw): SetupSearch {
  const part = oneOf(["record", "prompts"] as const, raw["part"]);
  return part ? setupSearch({ ...raw, part }) : { part: "kept" };
}

export interface SignInSearch {
  /** Where to go afterwards. Only a path of our own, so that a link cannot lead to another site. */
  next?: string;
}

export const signInSearch = (raw: Raw): SignInSearch => {
  const next = text(raw["next"]);
  return next && /^\/(?![/\\])/.test(next) ? { next } : {};
};
