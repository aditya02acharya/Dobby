import type { JobDetail } from "@/api/contract";

// What a job that has reached a limit could be given.

export type Reached = "money" | "time" | "day";

type Facts = Pick<JobDetail, "time" | "spend">;

/** The server names the limit of the day. Which one of the job's own it was is read from the job. */
export function reachedLimit({ time }: Facts, kind: string): Reached {
  if (kind === "day_limit") return "day";
  const { working_seconds: worked, working_limit_seconds: limit } = time;
  return limit !== null && worked >= limit ? "time" : "money";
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
