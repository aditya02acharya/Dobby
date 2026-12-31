import type { CheckStatus } from "@/api/contract";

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
