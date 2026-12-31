import type { Check, Gap, JobDetail } from "@/api/contract";

export interface SortedGaps {
  /** Something was found missing or wrong. */
  found: Gap[];
  /** Nothing was found wrong there. It only has to be looked at, for the first time or again. */
  unmade: Gap[];
  /** Checks that had no file to look at, because it was not written. They follow from that one gap. */
  idle: Gap[];
}

const UNMADE: ReadonlySet<Check["status"]> = new Set(["stale", "not_run"]);

/** Many gaps can have one cause, and then they are one thing to say. */
export function sortGaps({ outcome, checks, deliverables }: Pick<JobDetail, "outcome" | "checks" | "deliverables">): SortedGaps {
  const unwritten = new Set(deliverables.filter((each) => each.current_version === 0).map((each) => each.id));
  const nothingWritten = unwritten.size > 0 && unwritten.size === deliverables.length;
  const sorted: SortedGaps = { found: [], unmade: [], idle: [] };
  for (const gap of outcome?.gaps ?? []) {
    const check = checks.find(({ id }) => id === gap.check_id);
    const status = check?.status;
    if (status && UNMADE.has(status)) sorted.unmade.push(gap);
    else if (status === "could_not_run" && (nothingWritten || (check?.deliverable_id && unwritten.has(check.deliverable_id)))) sorted.idle.push(gap);
    else sorted.found.push(gap);
  }
  return sorted;
}
