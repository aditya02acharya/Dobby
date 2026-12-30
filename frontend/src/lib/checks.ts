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

export function checkWord(status: CheckStatus): string {
  return words[status];
}

/** Checks that still stand between the job and completion. */
export function openChecks<T extends Pick<Check, "status" | "required">>(checks: readonly T[]): T[] {
  return checks.filter((check) => check.required && check.status !== "passed" && check.status !== "waived");
}
