import type {
  Action,
  ActionStatus,
  ClauseOrigin,
  CommandKind,
  DeliverableKind,
  JobStatus,
  NotifyWhen,
  Permission,
  Role,
  SpendPurpose,
  Verb,
} from "@/api/contract";

// How the contract's values read in the interface. Only words live here.

export const originWords: Record<ClauseOrigin, string> = {
  stated: "You said",
  assumed: "Dobby assumed",
  amended: "You changed",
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
  action: "Outside actions",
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

/** Joins words as a sentence does: "read, draft or change". */
export function list(words: readonly string[], last: "and" | "or" = "and"): string {
  if (words.length < 2) return words.join("");
  return `${words.slice(0, -1).join(", ")} ${last} ${words.at(-1)}`;
}

const small = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten"];

/** A number at the start of a sentence: "Three", "12". */
export function numberWord(n: number): string {
  return small[n] ?? String(n);
}

/** An action as a question. The server names an email in words, and other effects by what they call. */
export function askWords({ title, tool }: Pick<Action, "title" | "tool">): string {
  const opening = { email: "", web_request: "Send a ", mcp_call: "Use " }[tool];
  return `${opening}${title.replace(/\?$/, "")}?`;
}
