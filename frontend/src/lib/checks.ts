import type { Check, CheckStatus } from "@/api/contract";

export const CHECK_STATUSES: readonly CheckStatus[] = [
  "failed",
  "could_not_run",
  "passed",
  "waived",
  "running",
  "stale",
  "not_run",
];

const words: Record<CheckStatus, string> = {
  failed: "failed",
  could_not_run: "could not run",
  passed: "passed",
  waived: "waived",
  running: "running now",
  stale: "out of date",
  not_run: "not yet run",
};

export type Tally = Record<CheckStatus, number>;

export function tally(checks: readonly Pick<Check, "status">[]): Tally {
  const counts = Object.fromEntries(CHECK_STATUSES.map((status) => [status, 0])) as Tally;
  for (const check of checks) counts[check.status] += 1;
  return counts;
}

export function checkWord(status: CheckStatus): string {
  return words[status];
}

/** "1 failed, 6 passed, 2 running now, 3 not yet run", with the worst first. After the job has ended, "3 not run". */
export function tallyWords(counts: Tally, ended = false): string {
  const parts = CHECK_STATUSES.filter((status) => counts[status] > 0).map((status) => `${counts[status]} ${ended && status === "not_run" ? "not run" : words[status]}`);
  return parts.length > 0 ? parts.join(", ") : "none planned yet";
}

/** Checks that still stand between the job and completion. */
export function openChecks<T extends Pick<Check, "status" | "required">>(checks: readonly T[]): T[] {
  return checks.filter((check) => check.required && check.status !== "passed" && check.status !== "waived");
}
