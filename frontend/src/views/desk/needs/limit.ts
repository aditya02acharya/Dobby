import type { JobDetail } from "@/api/contract";

// What a job that has reached a limit could be given. The server says only that a limit was
// reached, so which one it was is read from the job.

export type Reached = "money" | "time" | "day";

type Facts = Pick<JobDetail, "time" | "spend">;

export function reachedLimit({ time }: Facts, dayIsSpent: boolean): Reached {
  const { working_seconds: worked, working_limit_seconds: limit } = time;
  if (limit !== null && worked >= limit) return "time";
  return dayIsSpent ? "day" : "money";
}

/** Half as much again in whole dollars, unless the server knows better. Never past what may be allowed. */
export function largerBudget({ spend }: Facts, suggested: string | null, most: string | null): string {
  if (suggested !== null) return suggested;
  const now = Math.max(Number(spend.limit_usd ?? 0), Number(spend.spent_usd));
  const larger = Math.max(Math.ceil(now * 1.5), 1);
  return String(most === null ? larger : Math.min(larger, Number(most)));
}

/** Half as long again, in steps of half an hour. */
export function longerWork({ time }: Facts): number {
  const minutes = (time.working_limit_seconds ?? time.working_seconds) / 60;
  return minutes + Math.max(30, Math.ceil(minutes / 2 / 30) * 30);
}
