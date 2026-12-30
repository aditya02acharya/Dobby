import type { QueryClient, QueryKey } from "@tanstack/react-query";
import type { TraceEvent } from "@/api/contract";
import { keys } from "@/api/keys";

/** Several events often arrive together, so refetching waits until they have. */
const GATHER = 120;

/** What to read again after an event that belongs to no job, by the first part of its type. */
const byTopic: Record<string, readonly QueryKey[]> = {
  standing: [keys.standing],
  notice: [],
  memory: [keys.memory, keys.learning],
  prompt: [keys.prompts, keys.learning],
  gateway: [keys.gateways, keys.models, keys.settings],
  model: [keys.models],
  settings: [keys.settings, keys.people, keys.connections, keys.session],
};

/** Events that end what `live` was showing. */
const ENDS_LIVE = new Set(["deliverable.version", "step.finished", "job.status", "outcome"]);

export function endsLive(event: TraceEvent): boolean {
  return ENDS_LIVE.has(event.type);
}

function keysFor(event: TraceEvent): readonly QueryKey[] {
  const topic = event.type.split(".")[0] ?? "";
  const about = byTopic[topic] ?? [];
  if (event.job_id === null) return [keys.desk, ...about];
  const listed = topic === "job" || topic === "outcome" ? [keys.jobs] : [];
  return [keys.job(event.job_id), keys.desk, ...listed, ...(topic === "standing" ? about : [])];
}

/** Turns events into refetches of whatever is on the page. */
export function createInvalidator(client: QueryClient) {
  const waiting = new Map<string, QueryKey>();
  let timer: ReturnType<typeof setTimeout> | undefined;

  const flush = () => {
    timer = undefined;
    for (const queryKey of waiting.values()) void client.invalidateQueries({ queryKey });
    waiting.clear();
  };
  return {
    note(event: TraceEvent): void {
      for (const key of keysFor(event)) waiting.set(JSON.stringify(key), key);
      timer ??= setTimeout(flush, GATHER);
    },
    everything(): void {
      void client.invalidateQueries();
    },
  };
}
