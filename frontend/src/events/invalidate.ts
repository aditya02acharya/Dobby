import type { QueryClient, QueryKey } from "@tanstack/react-query";
import type { TraceEvent } from "@/api/contract";
import { keys } from "@/api/keys";

/** Several events often arrive together, so refetching waits until they have. */
const GATHER = 120;
/** Nobody reads faster than this, and a long job is large and has an event every moment. */
const AT_MOST_EVERY = 2_000;
const pause = (milliseconds: number) => new Promise((resolve) => setTimeout(resolve, milliseconds));

/** What to read again after an event that belongs to no job, by the first part of its type. */
const byTopic: Record<string, readonly QueryKey[]> = {
  standing: [keys.standing],
  notice: [],
  job: [keys.jobs],
  kept: [keys.kept, keys.learning],
  prompt: [keys.prompts, keys.learning],
  gateway: [keys.gateways, keys.models, keys.settings],
  model: [keys.models],
  settings: [keys.settings, keys.people, keys.connections, keys.session],
};

function keysFor(event: TraceEvent): readonly QueryKey[] {
  const topic = event.type.split(".")[0] ?? "";
  const about = byTopic[topic] ?? [];
  if (event.job_id === null) {
    // One that was deleted belongs to nobody any more, and its page has to find that out.
    const deleted = event.type === "job.deleted" ? event.data["job_id"] : undefined;
    return [keys.desk, ...about, ...(typeof deleted === "string" ? [keys.job(deleted)] : [])];
  }
  const listed = topic === "job" || topic === "outcome" ? [keys.jobs] : [];
  return [keys.job(event.job_id), keys.desk, ...listed, ...(topic === "standing" || topic === "kept" ? about : [])];
}

/** Turns events into refetches of whatever is on the page. */
export function createInvalidator(client: QueryClient) {
  const waiting = new Map<string, QueryKey>();
  /** What is being read now, and whether an event has overtaken it. */
  const reading = new Map<string, "current" | "overtaken">();
  let timer: ReturnType<typeof setTimeout> | undefined;
  let isClosed = false;

  // Reading again cancels a request that is on its way. A busy job has events faster than an answer
  // comes, and its page would then never change, so the next request waits for the last one.
  // The first event after a rest is on the page at once.
  const read = async (name: string, queryKey: QueryKey): Promise<void> => {
    if (reading.has(name)) {
      reading.set(name, "overtaken");
      return;
    }
    reading.set(name, "current");
    await Promise.all([client.invalidateQueries({ queryKey }), pause(AT_MOST_EVERY)]);
    const again = reading.get(name) === "overtaken" && !isClosed;
    reading.delete(name);
    if (again) void read(name, queryKey);
  };

  const flush = () => {
    timer = undefined;
    for (const [name, queryKey] of waiting) void read(name, queryKey);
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
    /** Nothing that was read still holds, for example because the database is another one. */
    startOver(): void {
      void client.resetQueries();
    },
    close(): void {
      isClosed = true;
      clearTimeout(timer);
      waiting.clear();
    },
  };
}
