import { useSyncExternalStore } from "react";
import type { FileInfo, JobCreate, LimitsInput, StandingWrite } from "@/api/contract";
import type { Line } from "@/lib/brief";
import { countWritten, linesOf, requestOf } from "@/lib/brief";
import type { Plan } from "@/lib/standing";

// The brief that is being written. The sheet on the desk and the page for a new job show the same
// one, and it outlasts a reload, because losing what somebody wrote is the worst thing a form can do.

export interface Draft {
  lines: Line[];
  files: FileInfo[];
  /** Null follows the defaults. */
  model: string | null;
  reviewModel: string | null;
  limits: LimitsInput;
  viewers: string[];
  approvers: string[];
  /** Set when it should start later or repeat. */
  plan: Plan | null;
}

const KEY = "dobby-draft";
const listeners = new Set<() => void>();
let owner: string | undefined;
let draft: Draft = blank();

export function blank(): Draft {
  return { lines: linesOf(""), files: [], model: null, reviewModel: null, limits: {}, viewers: [], approvers: [], plan: null };
}

function store(next: Draft): void {
  draft = next;
  try {
    sessionStorage.setItem(KEY, JSON.stringify({ owner, draft }));
  } catch {
    // Storage can be blocked. The draft then lasts until the page is closed.
  }
  for (const listener of listeners) listener();
}

/** Call before the first use. Somebody else who signs in on this computer starts with a blank sheet. */
export function claimDraft(person: string): void {
  if (owner === person) return;
  owner = person;
  draft = blank();
  try {
    const kept = JSON.parse(sessionStorage.getItem(KEY) ?? "null") as { owner?: string; draft?: Partial<Draft> } | null;
    if (kept?.owner === person) draft = { ...draft, ...kept.draft };
  } catch {
    // Unreadable or blocked: a blank sheet is right.
  }
}

/** The draft as it is this moment, for sending: a limit may have been set a moment ago. */
export function currentDraft(): Draft {
  return draft;
}

export function changeDraft(change: Partial<Draft> | ((now: Draft) => Partial<Draft>)): void {
  store({ ...draft, ...(typeof change === "function" ? change(draft) : change) });
}

export function clearDraft(): void {
  store(blank());
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useDraft(): Draft {
  return useSyncExternalStore(subscribe, currentDraft);
}

export function isBlank({ lines, files }: Draft): boolean {
  return countWritten(lines) === 0 && files.length === 0;
}

export function jobFrom({ lines, files, model, reviewModel, limits, viewers, approvers }: Draft): JobCreate {
  return {
    request: requestOf(lines),
    file_ids: files.map((file) => file.id),
    model,
    review_model: reviewModel,
    limits: Object.keys(limits).length > 0 ? limits : null,
    viewers,
    approvers,
  };
}

const LONGEST_TITLE = 80;

export function titleFrom(lines: readonly Line[]): string {
  const first = requestOf(lines).split("\n")[0] ?? "";
  return first.length <= LONGEST_TITLE ? first : `${first.slice(0, LONGEST_TITLE).replace(/\s+\S*$/, "")}…`;
}

export function standingFrom(from: Draft, plan: Plan): StandingWrite {
  const { deadline_at: deadline, ...limits } = from.limits;
  const { title, ...rest } = plan;
  return {
    ...rest,
    title: title.trim() || titleFrom(from.lines),
    request: requestOf(from.lines),
    model: from.model,
    // A fixed deadline would only suit the first of several runs.
    limits: plan.trigger.kind === "once" && deadline ? { ...limits, deadline_at: deadline } : limits,
  };
}
