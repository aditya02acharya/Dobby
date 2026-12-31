import type {
  Action,
  ActionStatus,
  ClauseOrigin,
  CommandKind,
  DeliverableKind,
  JobCard,
  JobStatus,
  MaterialUse,
  NotifyWhen,
  Permission,
  Role,
  SpendPurpose,
  Verb,
} from "@/api/contract";

// How the contract's values read in the interface. Only words live here.

/** Empty where a person's own words carry the line: that is the usual, and nothing is said about it. */
export const originWords: Record<ClauseOrigin, string> = {
  read: "",
  written: "",
  confirmed: "",
  kept: "From a preference",
  assumed: "Dobby assumed",
};

export const verbWords: Record<Verb, string> = {
  inspect: "read",
  draft: "draft",
  change: "change",
  share: "share",
  publish: "publish",
  spend: "spend",
};

export const permissionWords: Record<Permission, string> = {
  allow: "Allowed",
  ask: "Asks you",
  deny: "Not allowed",
};

export const jobStatusWords: Record<JobStatus, string> = {
  queued: "Waiting to start",
  running: "Working",
  waiting: "Waiting for you",
  paused: "Paused",
  complete: "Complete",
  partial: "Partial",
  blocked: "Blocked",
  cancelled: "Stopped",
};

/** Whether it would do something by itself. While Dobby has stopped, that is the one thing it does not. */
export const goesOn = ({ status }: Pick<JobCard, "status">): boolean => status === "queued" || status === "running";

/** What a job is doing, or why it is doing nothing. That of a paused one says who or what paused it. */
export function nowWords(job: Pick<JobCard, "status" | "activity">, live?: unknown): string {
  if (job.status === "paused") return job.activity || jobStatusWords.paused;
  return (typeof live === "string" && live) || job.activity || jobStatusWords[job.status];
}

export const actionStatusWords: Record<ActionStatus, string> = {
  proposed: "Waiting for your decision",
  approved: "Approved, not yet done",
  denied: "Refused",
  voided: "No longer valid",
  expired: "Expired",
  executing: "Being done now",
  confirmed: "Done, and confirmed",
  failed: "Did not happen",
  unknown: "It may or may not have happened",
};

/** Commands that carry no words of their own. */
export const commandWords: Partial<Record<CommandKind, string>> = {
  pause: "Pause",
  resume: "Go on",
  finish: "Finish with what it has",
  cancel: "Stop",
  revise: "Revise it",
};

export const kindWords: Record<DeliverableKind, string> = {
  answer: "Answer",
  document: "Document",
  slides: "Slides",
  spreadsheet: "Workbook",
  analysis: "Analysis",
  software: "Software",
  process: "Process",
  design: "Design",
  experiment: "Experiment",
  monitoring: "Monitoring",
  interactive: "Page to use",
};

/** What something handed over is for, as a verb: "Take facts from it". */
export const materialWords: Record<MaterialUse, string> = {
  facts: "Take facts from it",
  change: "Change it",
  look: "Copy its look",
  follow: "Follow its rules",
  background: "Know it, do not quote it",
};

export const purposeWords: Record<SpendPurpose, string> = {
  triage: "Reading the request",
  work: "Research and writing",
  delegated: "Assistants",
  review: "Checking",
  retry: "Retries",
  summary: "Keeping notes",
  probe: "Trying the model",
  learning: "Learning",
  closing: "Finishing",
};

export const notifyWords: Record<NotifyWhen, string> = {
  always: "every time",
  on_change: "only when something changes",
  on_problem: "only when there is a problem",
};

export const roleWords: Record<Role, string> = {
  owner: "Owner",
  approver: "Approver",
  member: "Member",
  viewer: "Viewer",
};

/** For a phrase in the middle of a sentence of ours, whether or not it came with a full stop. */
export const phrase = (words: string): string => words.replace(/\.$/, "");

/** Joins words as a sentence does: "read, draft or change". */
export function list(words: readonly string[], last: "and" | "or" = "and"): string {
  if (words.length < 2) return words.join("");
  return `${words.slice(0, -1).join(", ")} ${last} ${words.at(-1)}`;
}

/** "1–4, 7" out of 1, 2, 3, 4 and 7, which are in order. */
export function rangesOf(numbers: readonly number[]): string {
  const ranges: [number, number][] = [];
  for (const number of numbers) {
    const last = ranges.at(-1);
    if (last?.[1] === number - 1) last[1] = number;
    else ranges.push([number, number]);
  }
  return ranges.map(([from, to]) => (from === to ? `${from}` : `${from}${to === from + 1 ? ", " : "–"}${to}`)).join(", ");
}

const small = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten"];

/** A number at the start of a sentence: "Three", "12". */
export function numberWord(n: number): string {
  return small[n] ?? String(n);
}

/** What stands before a title that names only what is called. Other titles are words already. */
const openings: Record<string, string> = { web_request: "Send a ", mcp: "Use " };

/** An action as a question. */
export function askWords({ title, tool }: Pick<Action, "title" | "tool">): string {
  return `${openings[tool] ?? ""}${title.replace(/\?$/, "")}?`;
}
