import { useSyncExternalStore } from "react";
import type { FileInfo, JobCreate, LimitsInput, StandingWrite } from "@/api/contract";
import type { Line } from "@/lib/brief";
import type { Item } from "@/components/material/handing";
import { asMaterials, handTo, itemsAt } from "@/components/material/handing";
import { countWritten, linesOf, requestOf } from "@/lib/brief";
import type { Plan } from "@/lib/standing";

// The brief that is being written. The sheet on the desk and the page for a new job show the same
// one, and it outlasts a reload, because losing what somebody wrote is the worst thing a form can do.

export interface Draft {
  lines: Line[];
  /** Null follows the defaults. */
  model: string | null;
  reviewModel: string | null;
  limits: LimitsInput;
  viewers: string[];
  approvers: string[];
  /** Set when it should start later or repeat. */
  plan: Plan | null;
  /** The person took code back as text, so it is not offered as a file again. */
  asText: boolean;
}

/** Where the material of this sheet is kept. */
export const NEW_JOB = "new job";

const KEY = "dobby-draft";
const listeners = new Set<() => void>();
let owner: string | undefined;
let draft: Draft = blank();

export function blank(): Draft {
  return { lines: linesOf(""), model: null, reviewModel: null, limits: {}, viewers: [], approvers: [], plan: null, asText: false };
}

function keep(): void {
  try {
    sessionStorage.setItem(KEY, JSON.stringify({ owner, draft }));
  } catch {
    // Storage can be blocked. The draft then lasts until the page is closed.
  }
}

function store(next: Draft): void {
  draft = next;
  keep();
  for (const listener of listeners) listener();
}

/** Call before the first use. Somebody else who signs in on this computer starts with a blank sheet. */
export function claimDraft(person: string): void {
  if (owner === person) return;
  owner = person;
  draft = blank();
  try {
    const kept = JSON.parse(sessionStorage.getItem(KEY) ?? "null") as { owner?: string; draft?: Partial<Draft> } | null;
    if (kept?.owner === person) {
      draft = { ...draft, ...kept.draft };
      return;
    }
  } catch {
    // Unreadable or blocked: a blank sheet is right.
  }
  handTo(NEW_JOB).clear();
  keep(); // whose sheet it is, before there is a word on it: files alone belong to somebody too
}

/** The draft as it is this moment, for sending: a limit may have been set a moment ago. */
export function currentDraft(): Draft {
  return draft;
}

export function changeDraft(change: Partial<Draft> | ((now: Draft) => Partial<Draft>)): void {
  store({ ...draft, ...(typeof change === "function" ? change(draft) : change) });
}

export function clearDraft(): void {
  handTo(NEW_JOB).clear();
  store(blank());
}

/** A blank sheet with one thing on it, such as an earlier result to go on from. */
export function startWith(file: FileInfo, person: string): void {
  claimDraft(person); // the new sheet asks whose it is when it opens, and would empty one that is nobody's
  clearDraft();
  handTo(NEW_JOB).receive(file);
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useDraft(): Draft {
  return useSyncExternalStore(subscribe, currentDraft);
}

/** Start was pressed, and files are still on their way. It holds for every sheet that shows the draft. */
let starting = false;

export function setStarting(on: boolean): void {
  starting = on;
  for (const listener of listeners) listener();
}

export const useStarting = (): boolean => useSyncExternalStore(subscribe, () => starting);

export function isBlank({ lines }: Draft): boolean {
  return countWritten(lines) === 0 && itemsAt(NEW_JOB).length === 0;
}

export function jobFrom({ lines, model, reviewModel, limits, viewers, approvers }: Draft, items: readonly Item[]): JobCreate {
  return {
    request: requestOf(lines),
    materials: asMaterials(items, requestOf(lines), true),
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
