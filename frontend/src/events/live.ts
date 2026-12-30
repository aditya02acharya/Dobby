import { useCallback, useSyncExternalStore } from "react";
import type { LiveEvent } from "@/api/contract";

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

/** Drops a job's snapshots once the stored record has overtaken them. */
export function forgetLive(job: string): void {
  if (snapshots.delete(job)) tell(job);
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
