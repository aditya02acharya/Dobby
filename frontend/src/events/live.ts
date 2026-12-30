import { useCallback, useSyncExternalStore } from "react";
import type { JobDetail, LiveEvent, TraceEvent } from "@/api/contract";

// Text and activity that the server never stores. Each snapshot replaces the one before it.

const snapshots = new Map<string, readonly LiveEvent[]>();
const listeners = new Map<string, Set<() => void>>();
const nothing: readonly LiveEvent[] = [];

function tell(job: string): void {
  for (const listener of listeners.get(job) ?? []) listener();
}

function strandOf(event: LiveEvent): unknown {
  return event.data["strand_id"];
}

export function receiveLive(event: LiveEvent): void {
  const others = (snapshots.get(event.job_id) ?? nothing).filter(
    (each) => each.kind !== event.kind || strandOf(each) !== strandOf(event),
  );
  snapshots.set(event.job_id, [...others, event]);
  tell(event.job_id);
}

/** Drops a job's snapshots, for when it stops working. */
function forgetLive(job: string): void {
  if (snapshots.delete(job)) tell(job);
}

function forgetDrafts(job: string, overtaken: (draft: LiveEvent) => boolean): void {
  const before = snapshots.get(job) ?? nothing;
  const after = before.filter((each) => each.kind !== "draft" || !overtaken(each));
  if (after.length === before.length) return;
  snapshots.set(job, after);
  tell(job);
}

/**
 * Drops what the stored record has overtaken. A step that ends takes the text of its own agent
 * with it and leaves that of the others, and what a job is doing stays until it says something new.
 */
export function settleLive(event: TraceEvent): void {
  const job = event.job_id;
  if (job === null) return;
  switch (event.type) {
    case "step.finished":
      forgetDrafts(job, (draft) => strandOf(draft) === event.data["strand_id"]);
      break;
    case "deliverable.version":
      // Text without a file is a direct answer, which this version now holds.
      forgetDrafts(job, (draft) => (draft.data["deliverable_id"] ?? event.data["deliverable_id"]) === event.data["deliverable_id"]);
      break;
    case "job.status":
      if (event.data["status"] !== "running") forgetLive(job);
      break;
    case "outcome":
      forgetLive(job);
      break;
  }
}

/** For the end of a session: the next person starts with nothing of the last one's. */
export function forgetAllLive(): void {
  const jobs = [...snapshots.keys()];
  snapshots.clear();
  for (const job of jobs) tell(job);
}

/** What a job is doing at this moment: one snapshot for each kind and strand. */
export function useLive(job: string): readonly LiveEvent[] {
  const subscribe = useCallback(
    (listener: () => void) => {
      const waiting = listeners.get(job) ?? new Set();
      waiting.add(listener);
      listeners.set(job, waiting);
      return () => {
        waiting.delete(listener);
        if (waiting.size === 0) listeners.delete(job);
      };
    },
    [job],
  );
  return useSyncExternalStore(subscribe, () => snapshots.get(job) ?? nothing);
}

export interface LiveText {
  text: string;
  /** The deliverable being written, when the server says which. */
  deliverableId: string | null;
  strandId: string | null;
}

function field(event: LiveEvent, name: string): string | null {
  const value = event.data[name];
  return typeof value === "string" && value !== "" ? value : null;
}

/** Text being written now. It is not saved and not checked, so draw it in pencil. */
export function useLiveText(job: string): LiveText | null {
  const writing = useLive(job).findLast((event) => field(event, "text") !== null);
  if (!writing) return null;
  return {
    text: field(writing, "text") ?? "",
    deliverableId: field(writing, "deliverable_id"),
    strandId: field(writing, "strand_id"),
  };
}

/**
 * The file that a text in the making belongs to. A direct answer names no file: it is what the
 * agent in charge says, so there it is the answer. Elsewhere, words without a file are the
 * agent talking to itself, and are not shown.
 */
export function fileOfDraft(job: JobDetail, live: LiveText): string | null {
  if (live.deliverableId !== null) return live.deliverableId;
  const lead = job.strands.find((strand) => strand.role === "lead");
  if (job.mode !== "direct" || live.strandId !== (lead?.id ?? null)) return null;
  return job.deliverables.find((each) => each.kind === "answer")?.id ?? null;
}
