import type { Check, Gap, JobDetail } from "@/api/contract";

export interface SortedGaps {
  /** Something was found missing or wrong. */
  found: Gap[];
  /** Nothing was found wrong there. It only has to be looked at, for the first time or again. */
  unmade: Gap[];
  /** Checks that had no file to look at, because none was written. They follow from that one gap. */
  idle: Gap[];
}

const UNMADE: ReadonlySet<Check["status"]> = new Set(["stale", "not_run"]);

/** Many gaps can have one cause, and then they are one thing to say. */
export function sortGaps({ outcome, checks, deliverables }: Pick<JobDetail, "outcome" | "checks" | "deliverables">): SortedGaps {
  const nothingWritten = deliverables.length > 0 && deliverables.every((each) => each.current_version === 0);
  const sorted: SortedGaps = { found: [], unmade: [], idle: [] };
  for (const gap of outcome?.gaps ?? []) {
    const status = checks.find((check) => check.id === gap.check_id)?.status;
    if (status && UNMADE.has(status)) sorted.unmade.push(gap);
    else if (nothingWritten && status === "could_not_run") sorted.idle.push(gap);
    else sorted.found.push(gap);
  }
  return sorted;
}
